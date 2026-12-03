<?php
declare(strict_types=1);
// if (session_status() !== PHP_SESSION_ACTIVE) session_start();
require_once __DIR__ . '/initiate.php';
header('Content-Type: application/json; charset=utf-8');

function dashboardRespond(array $data, int $status = 200): never {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

if (empty($_SESSION['logged_in']) || empty($_SESSION['user_id'])) {
    dashboardRespond(['success' => false, 'message' => 'Please log in again.'], 401);
}
$userId = (int)$_SESSION['user_id'];
if (empty($_SESSION['eqlab_csrf'])) {
    $_SESSION['eqlab_csrf'] = bin2hex(random_bytes(32));
}

try {
    $userStmt = $conn->prepare('SELECT full_name, email, age, gender FROM users WHERE user_id = ? LIMIT 1');
    $userStmt->bind_param('i', $userId);
    $userStmt->execute();
    $user = $userStmt->get_result()->fetch_assoc();
    $userStmt->close();
    if (!$user) dashboardRespond(['success' => false, 'message' => 'User account was not found.'], 404);

    $countStmt = $conn->prepare('SELECT COUNT(*) AS total FROM assessment_sessions WHERE user_id = ? AND is_complete = 1');
    $countStmt->bind_param('i', $userId);
    $countStmt->execute();
    $testsTaken = (int)$countStmt->get_result()->fetch_assoc()['total'];
    $countStmt->close();

    $latestStmt = $conn->prepare(
        'SELECT s.session_id, s.completed_at, p.overall_score, p.profile_type
         FROM assessment_sessions s
         LEFT JOIN eq_profiles p ON p.session_id = s.session_id AND p.user_id = s.user_id
         WHERE s.user_id = ? AND s.is_complete = 1
         ORDER BY s.completed_at DESC, s.session_id DESC LIMIT 1'
    );
    $latestStmt->bind_param('i', $userId);
    $latestStmt->execute();
    $latest = $latestStmt->get_result()->fetch_assoc();
    $latestStmt->close();

  // Return up to six recent completed assessment scores for the progress bar chart.
    $assessmentHistory = [];
    $historyStmt = $conn->prepare(
        'SELECT s.session_id, s.completed_at, p.overall_score
         FROM assessment_sessions s
         LEFT JOIN eq_profiles p ON p.session_id = s.session_id AND p.user_id = s.user_id
         WHERE s.user_id = ? AND s.is_complete = 1
         ORDER BY s.completed_at DESC, s.session_id DESC LIMIT 6'
    );
    $historyStmt->bind_param('i', $userId);
    $historyStmt->execute();
    $historyResult = $historyStmt->get_result();
    while ($row = $historyResult->fetch_assoc()) {
        $assessmentHistory[] = [
            'session_id' => (int)$row['session_id'],
            'completed_at' => $row['completed_at'],
            'overall_score' => $row['overall_score'] === null ? null : (float)$row['overall_score']
        ];
    }
    $historyStmt->close();
    $assessmentHistory = array_reverse($assessmentHistory);

    $domainScores = [];
    if ($latest) {
        $scoreStmt = $conn->prepare(
            "SELECT domain, normalized_score FROM scores
             WHERE session_id = ? AND user_id = ? AND facet = ''
             ORDER BY score_id ASC"
        );
        $sessionId = (int)$latest['session_id'];
        $scoreStmt->bind_param('ii', $sessionId, $userId);
        $scoreStmt->execute();
        $scoreResult = $scoreStmt->get_result();
        while ($row = $scoreResult->fetch_assoc()) {
            $domainScores[] = [
                'domain' => (string)$row['domain'],
                'score' => $row['normalized_score'] === null ? null : (float)$row['normalized_score']
            ];
        }
        $scoreStmt->close();
    }

    // Quiz scores are taken only from this user's progress log records.
    $quizHistory = [];
    $quizStmt = $conn->prepare(
        "SELECT log_id, quiz_id, score_achieved, logged_at, action
         FROM progress_logs
         WHERE user_id = ? AND action = 'quiz_attempted' AND score_achieved IS NOT NULL
         ORDER BY logged_at DESC, log_id DESC LIMIT 8"
    );
    $quizStmt->bind_param('i', $userId);
    $quizStmt->execute();
    $quizResult = $quizStmt->get_result();
    while ($row = $quizResult->fetch_assoc()) {
        $quizHistory[] = [
            'log_id' => (int)$row['log_id'],
            'quiz_id' => $row['quiz_id'] === null ? null : (int)$row['quiz_id'],
            'score' => (float)$row['score_achieved'],
            'logged_at' => (string)$row['logged_at']
        ];
    }
    $quizStmt->close();

    // Some earlier implementations may log a passing result without a separate attempted event.
    if (!$quizHistory) {
        $passedStmt = $conn->prepare(
            "SELECT log_id, quiz_id, score_achieved, logged_at
             FROM progress_logs
             WHERE user_id = ? AND action = 'quiz_passed' AND score_achieved IS NOT NULL
             ORDER BY logged_at DESC, log_id DESC LIMIT 8"
        );
        $passedStmt->bind_param('i', $userId);
        $passedStmt->execute();
        $passedResult = $passedStmt->get_result();
        while ($row = $passedResult->fetch_assoc()) {
            $quizHistory[] = [
                'log_id' => (int)$row['log_id'],
                'quiz_id' => $row['quiz_id'] === null ? null : (int)$row['quiz_id'],
                'score' => (float)$row['score_achieved'],
                'logged_at' => (string)$row['logged_at']
            ];
        }
        $passedStmt->close();
    }
    $quizHistory = array_reverse($quizHistory);
    $latestQuiz = $quizHistory ? $quizHistory[count($quizHistory) - 1] : null;

    $lessonStmt = $conn->prepare(
        "SELECT
            COUNT(DISTINCT CASE WHEN action = 'lesson_completed' THEN lesson_id END) AS completed_lessons,
            COUNT(DISTINCT CASE WHEN action IN ('lesson_started', 'lesson_completed') THEN lesson_id END) AS started_lessons,
            MAX(logged_at) AS last_activity
         FROM progress_logs
         WHERE user_id = ? AND lesson_id IS NOT NULL"
    );
    $lessonStmt->bind_param('i', $userId);
    $lessonStmt->execute();
    $lessonStats = $lessonStmt->get_result()->fetch_assoc();
    $lessonStmt->close();

    $totalLessons = 0;
    $totalLessonsResult = $conn->query('SELECT COUNT(*) AS total FROM lessons');
    if ($totalLessonsResult) $totalLessons = (int)$totalLessonsResult->fetch_assoc()['total'];

    $activityHistory = [];
    $activityStmt = $conn->prepare(
        "SELECT action, COUNT(*) AS total, DATE(logged_at) AS activity_date
         FROM progress_logs
         WHERE user_id = ? AND action IN ('lesson_started', 'lesson_completed', 'quiz_attempted', 'quiz_passed')
         GROUP BY DATE(logged_at), action
         ORDER BY activity_date DESC LIMIT 12"
    );
    $activityStmt->bind_param('i', $userId);
    $activityStmt->execute();
    $activityResult = $activityStmt->get_result();
    while ($row = $activityResult->fetch_assoc()) {
        $activityHistory[] = [
            'action' => (string)$row['action'],
            'total' => (int)$row['total'],
            'date' => (string)$row['activity_date']
        ];
    }
    $activityStmt->close();

    dashboardRespond([
        'success' => true,
        'user' => [
            'full_name' => (string)$user['full_name'],
            'email' => (string)$user['email'],
            'age' => $user['age'] === null ? '' : (int)$user['age'],
            'gender' => (string)($user['gender'] ?? '')
        ],
        'tests_taken' => $testsTaken,
        'latest_assessment' => $latest ? [
            'session_id' => (int)$latest['session_id'],
            'completed_at' => $latest['completed_at'],
            'overall_score' => $latest['overall_score'] === null ? null : (float)$latest['overall_score'],
            'profile_type' => $latest['profile_type']
        ] : null,
        'domain_scores' => $domainScores,
        'assessment_history' => $assessmentHistory,
        'quiz_history' => $quizHistory,
        'latest_quiz' => $latestQuiz,
        'lesson_progress' => [
            'completed' => (int)($lessonStats['completed_lessons'] ?? 0),
            'started' => (int)($lessonStats['started_lessons'] ?? 0),
            'total' => $totalLessons,
            'last_activity' => $lessonStats['last_activity'] ?? null
        ],
        'activity_history' => array_reverse($activityHistory),
        'csrf_token' => $_SESSION['eqlab_csrf']
    ]);
} catch (Throwable $e) {
    error_log('EQLab dashboard data error: ' . $e->getMessage());
    dashboardRespond(['success' => false, 'message' => 'Unable to load dashboard data. Check the PHP error log.'], 500);
}
?>
