<?php
declare(strict_types=1);

if (session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}

require_once __DIR__ . '/initiate.php';

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store, no-cache, must-revalidate');

function quizRespond(array $payload, int $status = 200): void {
    http_response_code($status);
    echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function getGeminiConfig(): array {
    $config = [];
    $candidatePaths = [
        dirname(__DIR__, 2) . DIRECTORY_SEPARATOR . 'gemini_config.php',
        dirname(__DIR__, 3) . DIRECTORY_SEPARATOR . 'gemini_config.php'
    ];

    foreach ($candidatePaths as $path) {
        if (is_file($path)) {
            $loaded = require $path;
            if (is_array($loaded)) {
                $config = $loaded;
                break;
            }
        }
    }

    return [
        'api_key' => (string)($config['api_key'] ?? getenv('GEMINI_API_KEY') ?: ''),
        'model' => (string)($config['model'] ?? getenv('GEMINI_MODEL') ?: 'gemini-3.8-flash')
    ];
}

function extractGeminiText(array $response): string {
    $parts = $response['candidates'][0]['content']['parts'] ?? [];
    $text = '';
    foreach ($parts as $part) {
        if (isset($part['text'])) {
            $text .= $part['text'];
        }
    }
    return trim($text);
}

function decodeGeneratedQuiz(string $text): ?array {
    $decoded = json_decode($text, true);
    if (is_array($decoded)) {
        return $decoded;
    }

    // Tolerate a JSON code fence if the model adds one despite the JSON mode.
    $clean = preg_replace('/^```(?:json)?\s*|\s*```$/i', '', trim($text));
    $decoded = json_decode((string)$clean, true);
    return is_array($decoded) ? $decoded : null;
}

function buildFocusFromResponses(mysqli $conn, int $userId, int $sessionId): array {
    $stmt = $conn->prepare(
        "SELECT q.section, q.facet, q.question_text, q.is_reverse,
                q.scale_min, q.scale_max, r.response_value
         FROM responses r
         INNER JOIN questions q ON q.question_id = r.question_id
         WHERE r.user_id = ? AND r.session_id = ?
         ORDER BY q.section, q.facet, q.question_id"
    );
    if (!$stmt) {
        throw new RuntimeException('Could not read the assessment responses.');
    }

    $stmt->bind_param('ii', $userId, $sessionId);
    $stmt->execute();
    $result = $stmt->get_result();
    $groups = [];

    while ($row = $result->fetch_assoc()) {
        $domain = trim((string)($row['section'] ?: $row['domain'] ?? ''));
        $facet = trim((string)($row['facet'] ?? ''));
        if ($domain === '' || $domain === 'Demographics') {
            continue;
        }

        $min = (int)$row['scale_min'];
        $max = (int)$row['scale_max'];
        $answer = (int)$row['response_value'];
        if ($max <= $min || $answer < $min || $answer > $max) {
            continue;
        }

        if ((int)$row['is_reverse'] === 1) {
            $answer = $min + $max - $answer;
        }

        $key = $domain . '|' . $facet;
        if (!isset($groups[$key])) {
            $groups[$key] = [
                'domain' => $domain,
                'facet' => $facet,
                'total' => 0,
                'possible' => 0,
                'items' => []
            ];
        }

        $groups[$key]['total'] += ($answer - $min);
        $groups[$key]['possible'] += ($max - $min);
        $groups[$key]['items'][] = (string)$row['question_text'];
    }

    $stmt->close();
    $focus = [];

    foreach ($groups as $group) {
        if ($group['possible'] <= 0) {
            continue;
        }
        $focus[] = [
            'domain' => $group['domain'],
            'facet' => $group['facet'],
            'score' => round(($group['total'] / $group['possible']) * 100, 2),
            'source' => 'calculated_from_assessment_responses',
            'assessment_items' => array_slice($group['items'], 0, 4)
        ];
    }

    usort($focus, static fn($a, $b) => $a['score'] <=> $b['score']);
    return $focus;
}

function fetchFocusAreas(mysqli $conn, int $userId, int $sessionId): array {
    $focus = [];

    // Prefer stored facet-level scores from the user's latest completed assessment.
    $stmt = $conn->prepare(
        "SELECT domain, facet, normalized_score, level
         FROM scores
         WHERE user_id = ? AND session_id = ?
           AND normalized_score IS NOT NULL
         ORDER BY normalized_score ASC
         LIMIT 10"
    );

    if ($stmt) {
        $stmt->bind_param('ii', $userId, $sessionId);
        $stmt->execute();
        $result = $stmt->get_result();

        while ($row = $result->fetch_assoc()) {
            $focus[] = [
                'domain' => (string)$row['domain'],
                'facet' => (string)$row['facet'],
                'score' => (float)$row['normalized_score'],
                'level' => (string)($row['level'] ?? ''),
                'source' => 'stored_scores'
            ];
        }
        $stmt->close();
    }

    if (!$focus) {
        $focus = buildFocusFromResponses($conn, $userId, $sessionId);
    }

    // If the score rows/responses are unavailable, use the latest profile's recorded priorities.
    if (!$focus) {
        $profileStmt = $conn->prepare(
            "SELECT weaknesses, priority_facets
             FROM eq_profiles
             WHERE user_id = ? AND session_id = ?
             ORDER BY generated_at DESC
             LIMIT 1"
        );
        if ($profileStmt) {
            $profileStmt->bind_param('ii', $userId, $sessionId);
            $profileStmt->execute();
            $profile = $profileStmt->get_result()->fetch_assoc();
            $profileStmt->close();

            if ($profile) {
                $priorities = trim((string)($profile['priority_facets'] ?? ''));
                $weaknesses = trim((string)($profile['weaknesses'] ?? ''));
                $raw = $priorities !== '' ? $priorities : $weaknesses;

                if ($raw !== '') {
                    $focus[] = [
                        'domain' => 'Emotional intelligence development',
                        'facet' => $raw,
                        'score' => null,
                        'source' => 'eq_profile_priorities'
                    ];
                }
            }
        }
    }

    return $focus;
}

function fetchLessons(mysqli $conn, array $focusAreas): array {
    $result = $conn->query(
        "SELECT lesson_id, facet, domain, title, content, difficulty
         FROM lessons
         ORDER BY lesson_id DESC
         LIMIT 30"
    );

    if (!$result) {
        throw new RuntimeException('Could not read EQLab lesson content.');
    }

    $lessons = [];
    $terms = [];
    foreach ($focusAreas as $area) {
        foreach (['domain', 'facet'] as $field) {
            $value = trim((string)($area[$field] ?? ''));
            if ($value !== '') {
                $terms[] = mb_strtolower($value);
            }
        }
    }

    while ($row = $result->fetch_assoc()) {
        $haystack = mb_strtolower(
            (string)$row['domain'] . ' ' . (string)$row['facet'] . ' ' .
            (string)$row['title']
        );
        $matches = false;

        foreach ($terms as $term) {
            if ($term !== '' && mb_strpos($haystack, $term) !== false) {
                $matches = true;
                break;
            }
        }

        $lessons[] = [
            'lesson_id' => (int)$row['lesson_id'],
            'domain' => (string)$row['domain'],
            'facet' => (string)$row['facet'],
            'title' => (string)$row['title'],
            'difficulty' => (string)$row['difficulty'],
            'content' => mb_substr((string)$row['content'], 0, 1800),
            'matches_focus' => $matches
        ];
    }

    usort($lessons, static fn($a, $b) => (int)$b['matches_focus'] <=> (int)$a['matches_focus']);
    return array_slice($lessons, 0, 8);
}

function generateWithGemini(string $apiKey, string $model, string $prompt): array {
    if (!function_exists('curl_init')) {
        throw new RuntimeException('PHP cURL is not enabled. Enable extension=curl in php.ini and restart Apache.');
    }

    $url = 'https://generativelanguage.googleapis.com/v1beta/models/' .
        rawurlencode($model) . ':generateContent';

    $body = [
        'contents' => [[
            'role' => 'user',
            'parts' => [['text' => $prompt]]
        ]],
        'generationConfig' => [
            'temperature' => 0.35,
            'responseMimeType' => 'application/json',
            'maxOutputTokens' => 5000
        ]
    ];

    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HTTPHEADER => [
            'Content-Type: application/json',
            'x-goog-api-key: ' . $apiKey
        ],
        CURLOPT_POSTFIELDS => json_encode($body, JSON_UNESCAPED_UNICODE),
        CURLOPT_CONNECTTIMEOUT => 15,
        CURLOPT_TIMEOUT => 75
    ]);

    $raw = curl_exec($ch);
    $curlError = curl_error($ch);
    $httpCode = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    if ($raw === false) {
        throw new RuntimeException('Could not connect to Gemini: ' . $curlError);
    }

    $decoded = json_decode($raw, true);
    if ($httpCode < 200 || $httpCode >= 300) {
        $apiMessage = $decoded['error']['message'] ?? ('HTTP ' . $httpCode);
        error_log('Gemini API error: ' . $apiMessage);
        throw new RuntimeException('Gemini API request failed: ' . $apiMessage);
    }

    if (!is_array($decoded)) {
        throw new RuntimeException('Gemini returned an invalid API response.');
    }

    $text = extractGeminiText($decoded);
    $quiz = decodeGeneratedQuiz($text);

    if (!$quiz || !isset($quiz['questions']) || !is_array($quiz['questions'])) {
        error_log('Gemini returned invalid quiz JSON: ' . mb_substr($text, 0, 1200));
        throw new RuntimeException('Gemini did not return a valid quiz. Please generate it again.');
    }

    return $quiz;
}

function validateGeneratedQuestions(array $generated): array {
    $items = array_slice($generated['questions'], 0, 5);
    if (count($items) !== 5) {
        throw new RuntimeException('Gemini must generate exactly five questions.');
    }

    $validated = [];
    foreach ($items as $index => $item) {
        $options = $item['options'] ?? [];
        $correct = strtoupper(trim((string)($item['correctOption'] ?? '')));

        if (
            !is_array($options) ||
            !in_array($correct, ['A', 'B', 'C', 'D'], true) ||
            !isset($options['A'], $options['B'], $options['C'], $options['D'])
        ) {
            throw new RuntimeException('Gemini generated a question with missing options or answer key.');
        }

        $question = trim((string)($item['question'] ?? ''));
        $explanation = trim((string)($item['explanation'] ?? ''));

        if ($question === '' || $explanation === '') {
            throw new RuntimeException('Gemini generated a question without its explanation.');
        }

        $cleanOptions = [];
        foreach (['A', 'B', 'C', 'D'] as $letter) {
            $optionText = trim((string)$options[$letter]);
            if ($optionText === '') {
                throw new RuntimeException('Gemini generated an empty answer option.');
            }
            $cleanOptions[$letter] = mb_substr($optionText, 0, 500);
        }

        $validated[] = [
            'question' => mb_substr($question, 0, 1600),
            'domain' => mb_substr(trim((string)($item['domain'] ?? '')), 0, 100),
            'facet' => mb_substr(trim((string)($item['facet'] ?? '')), 0, 100),
            'difficulty' => mb_substr(trim((string)($item['difficulty'] ?? 'Beginner')), 0, 30),
            'options' => $cleanOptions,
            'correctOption' => $correct,
            'explanation' => mb_substr($explanation, 0, 1200)
        ];
    }

    return $validated;
}

if (
    empty($_SESSION['logged_in']) ||
    $_SESSION['logged_in'] !== true ||
    empty($_SESSION['user_id'])
) {
    quizRespond(['success' => false, 'message' => 'Please log in before starting a practice quiz.'], 401);
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    quizRespond(['success' => false, 'message' => 'Only POST requests are accepted.'], 405);
}

$userId = (int)$_SESSION['user_id'];
$action = $_GET['action'] ?? '';
$input = json_decode(file_get_contents('php://input'), true);
$input = is_array($input) ? $input : [];

try {
    if ($action === 'generate') {
        $latestStmt = $conn->prepare(
            "SELECT session_id
             FROM assessment_sessions
             WHERE user_id = ? AND is_complete = 1
             ORDER BY completed_at DESC, session_id DESC
             LIMIT 1"
        );
        if (!$latestStmt) {
            throw new RuntimeException('Could not check the latest assessment.');
        }

        $latestStmt->bind_param('i', $userId);
        $latestStmt->execute();
        $latest = $latestStmt->get_result()->fetch_assoc();
        $latestStmt->close();

        if (!$latest) {
            quizRespond([
                'success' => false,
                'message' => 'Complete your EQ assessment first. EQLab uses your assessment results to personalise practice questions.'
            ], 400);
        }

        $sessionId = (int)$latest['session_id'];
        $focusAreas = fetchFocusAreas($conn, $userId, $sessionId);

        if (!$focusAreas) {
            quizRespond([
                'success' => false,
                'message' => 'No usable assessment scores were found for your latest assessment. Submit the assessment again, then retry.'
            ], 400);
        }

        $lessons = fetchLessons($conn, $focusAreas);
        $config = getGeminiConfig();
        $apiKey = trim($config['api_key']);
        $model = trim($config['model']);

        if ($apiKey === '' || $apiKey === 'PASTE_YOUR_GEMINI_API_KEY_HERE') {
            quizRespond([
                'success' => false,
                'message' => 'Gemini API key is not configured. Add it to C:\\xampp\\gemini_config.php outside the htdocs folder.'
            ], 503);
        }

        $promptData = [
            'weakest_assessment_areas_first' => $focusAreas,
            'relevant_database_lessons' => $lessons
        ];

        $prompt = "You are the EQLab adaptive learning quiz generator. Create exactly five educational, scenario-based multiple-choice questions to help a learner practise emotional-intelligence skills.\n\n" .
            "Use the supplied database context. Prioritise the lowest-scoring domains/facets first. When lesson content exists, base the learning objective and correct answer on that lesson. If the lessons array is empty, use the recorded weak domains/facets and assessment item wording only to identify the skill area; create realistic practice scenarios and do not pretend that a missing lesson was supplied.\n\n" .
            "These are learning exercises, not a clinical assessment or a validated measurement of emotional intelligence. Do not claim that a quiz result itself increases the user's EQ score. Each question must have one clearly best, teachable response, four plausible options A-D, and a short explanation that teaches the principle. Avoid vague questions where several options could reasonably be correct. Use supportive, non-judgmental language. Do not ask the learner to disclose private experiences.\n\n" .
            "Return one JSON object only, in this exact shape: {\"title\":\"short quiz title\",\"questions\":[{\"question\":\"scenario and question\",\"domain\":\"domain\",\"facet\":\"facet\",\"difficulty\":\"Beginner|Intermediate|Advanced\",\"options\":{\"A\":\"...\",\"B\":\"...\",\"C\":\"...\",\"D\":\"...\"},\"correctOption\":\"A\",\"explanation\":\"why the best response is appropriate\"}]}. Do not include answer keys in question text. Ensure exactly five question objects and correctOption is exactly A, B, C, or D.\n\n" .
            "DATABASE CONTEXT:\n" . json_encode($promptData, JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT);

        $generated = generateWithGemini($apiKey, $model, $prompt);
        $questions = validateGeneratedQuestions($generated);
        $title = trim((string)($generated['title'] ?? 'Your personalised practice quiz'));
        if ($title === '') {
            $title = 'Your personalised practice quiz';
        }

        $token = bin2hex(random_bytes(24));
        $_SESSION['practice_quiz'] = [
            'token' => $token,
            'user_id' => $userId,
            'session_id' => $sessionId,
            'focus_areas' => $focusAreas,
            'focus_label' => (string)$focusAreas[0]['domain'] .
                (!empty($focusAreas[0]['facet']) ? ' · ' . (string)$focusAreas[0]['facet'] : ''),
            'title' => mb_substr($title, 0, 150),
            'questions' => $questions,
            'created_at' => time()
        ];

        if (empty($_SESSION['practice_csrf'])) {
            $_SESSION['practice_csrf'] = bin2hex(random_bytes(32));
        }

        $publicQuestions = [];
        foreach ($questions as $question) {
            $publicQuestions[] = [
                'question' => $question['question'],
                'options' => $question['options']
            ];
        }

        quizRespond([
            'success' => true,
            'title' => mb_substr($title, 0, 150),
            'focus_label' => $_SESSION['practice_quiz']['focus_label'],
            'questions' => $publicQuestions,
            'quiz_token' => $token,
            'csrf_token' => $_SESSION['practice_csrf'],
            'model' => $model,
            'lessons_used' => count($lessons)
        ]);
    }

    if ($action === 'submit') {
        $quiz = $_SESSION['practice_quiz'] ?? null;
        if (
            !is_array($quiz) ||
            (int)($quiz['user_id'] ?? 0) !== $userId ||
            !isset($quiz['token']) ||
            !hash_equals((string)$quiz['token'], (string)($input['quiz_token'] ?? ''))
        ) {
            quizRespond(['success' => false, 'message' => 'This quiz session has expired. Generate a new quiz.'], 400);
        }

        if (
            empty($_SESSION['practice_csrf']) ||
            !hash_equals((string)$_SESSION['practice_csrf'], (string)($input['csrf_token'] ?? ''))
        ) {
            quizRespond(['success' => false, 'message' => 'Security check failed. Refresh the page and generate a new quiz.'], 403);
        }

        if (time() - (int)$quiz['created_at'] > 7200) {
            unset($_SESSION['practice_quiz']);
            quizRespond(['success' => false, 'message' => 'This quiz has expired. Generate a new one.'], 400);
        }

        $answers = $input['answers'] ?? null;
        if (!is_array($answers) || count($answers) !== 5) {
            quizRespond(['success' => false, 'message' => 'Please answer all five questions.'], 400);
        }

        $correctCount = 0;
        $review = [];

        foreach ($quiz['questions'] as $index => $question) {
            $selected = strtoupper(trim((string)($answers[(string)$index] ?? $answers[$index] ?? '')));
            if (!in_array($selected, ['A', 'B', 'C', 'D'], true)) {
                quizRespond(['success' => false, 'message' => 'One or more answers are missing.'], 400);
            }

            $correct = $question['correctOption'];
            $isCorrect = ($selected === $correct);
            if ($isCorrect) {
                $correctCount++;
            }

            $review[] = [
                'question' => $question['question'],
                'selected_label' => $selected . '. ' . $question['options'][$selected],
                'correct_label' => $correct . '. ' . $question['options'][$correct],
                'explanation' => $question['explanation'],
                'is_correct' => $isCorrect
            ];
        }

        $score = round(($correctCount / count($quiz['questions'])) * 100, 2);

        // One progress row represents the complete generated quiz attempt.
        // quiz_id remains NULL because generated quizzes are not rows in the static quizzes table.
        $logStmt = $conn->prepare(
            "INSERT INTO progress_logs
             (user_id, lesson_id, quiz_id, action, score_achieved, logged_at)
             VALUES (?, NULL, NULL, 'quiz_attempted', ?, NOW())"
        );

        if (!$logStmt) {
            throw new RuntimeException('Could not prepare the progress record.');
        }

        $logStmt->bind_param('id', $userId, $score);
        if (!$logStmt->execute()) {
            throw new RuntimeException('Could not save your quiz result to progress_logs.');
        }
        $logStmt->close();

        $focusLabel = (string)($quiz['focus_label'] ?? 'Personalised practice');
        unset($_SESSION['practice_quiz']);

        quizRespond([
            'success' => true,
            'score' => $score,
            'correct' => $correctCount,
            'total' => count($review),
            'focus_label' => $focusLabel,
            'results' => $review,
            'saved_to_progress_logs' => true
        ]);
    }

    quizRespond(['success' => false, 'message' => 'Unknown quiz action.'], 400);

} catch (Throwable $e) {
    error_log('EQLab practice quiz error: ' . $e->getMessage());
    quizRespond([
        'success' => false,
        'message' => $e->getMessage()
    ], 500);
}
?>
