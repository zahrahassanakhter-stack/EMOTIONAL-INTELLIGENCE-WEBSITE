<?php
declare(strict_types=1);

ob_start(); // swallow stray output (BOM, echo, warnings) so the reply is always clean JSON

require_once __DIR__ . "/initiate.php";
if (session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}

header("Content-Type: application/json; charset=utf-8");

const QUESTION_COUNT = 30;
// Must match the port you start uvicorn with (README and our instructions use 8000).
const AI_API_BASE = "http://127.0.0.1:8000/api/v1";

/*
 * Model input order = question_id order (1..30), the same as questionnaire.json in ml/.
 * Send RAW answers exactly as the respondent chose them: the AI service applies reverse
 * scoring (question_id 6, 24, 30) from its own server-side config. Do NOT reverse here.
 */

function respond(array $payload, int $status = 200): never {
    if (ob_get_length()) {
        ob_clean();
    }
    http_response_code($status);
    echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function requireLogin(): int {
    if (empty($_SESSION["logged_in"]) || empty($_SESSION["user_id"])) {
        respond(["error" => "Your session has expired. Please log in again."], 401);
    }
    return (int)$_SESSION["user_id"];
}

// FastAPI sends validation problems (HTTP 422) as a list; turn it into readable text.
function formatApiDetail(mixed $detail): string {
    if (is_string($detail)) {
        return $detail;
    }
    if (!is_array($detail)) {
        return "";
    }
    $parts = [];
    foreach ($detail as $item) {
        if (is_array($item) && isset($item["msg"])) {
            $loc = (isset($item["loc"]) && is_array($item["loc"])) ? implode(".", array_map("strval", $item["loc"])) : "";
            $parts[] = ($loc !== "" ? $loc . ": " : "") . (string)$item["msg"];
        } else {
            $parts[] = is_string($item) ? $item : (string)json_encode($item);
        }
    }
    return implode("; ", $parts);
}

function apiPost(string $endpoint, array $payload): array {
    if (!function_exists("curl_init")) {
        throw new RuntimeException("PHP cURL is not enabled. Enable the curl extension in XAMPP's php.ini.");
    }

    $ch = curl_init(AI_API_BASE . $endpoint);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HTTPHEADER => ["Content-Type: application/json", "Accept: application/json"],
        CURLOPT_POSTFIELDS => json_encode($payload),
        CURLOPT_CONNECTTIMEOUT => 5,
        CURLOPT_TIMEOUT => 45
    ]);

    $body = curl_exec($ch);
    $curlError = curl_error($ch);
    $httpCode = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    if ($body === false) {
        throw new RuntimeException("Could not connect to the AI service at " . AI_API_BASE . ". Start Uvicorn first. " . $curlError);
    }

    $decoded = json_decode($body, true);
    if ($httpCode < 200 || $httpCode >= 300) {
        $detail = is_array($decoded) ? formatApiDetail($decoded["detail"] ?? $decoded["error"] ?? "") : "";
        throw new RuntimeException("AI service returned HTTP " . $httpCode . ($detail ? ": " . $detail : "."));
    }
    if (!is_array($decoded)) {
        throw new RuntimeException("The AI service returned an invalid response.");
    }
    return $decoded;
}

function getQuestions(mysqli $conn): array {
    $result = $conn->query(
        "SELECT question_id, question_code, question_text, section, scale_min, scale_max
         FROM questions
         WHERE question_id BETWEEN 1 AND 30
         ORDER BY question_id ASC"
    );
    if (!$result) {
        throw new RuntimeException("Database could not load assessment questions.");
    }

    $questions = [];
    while ($row = $result->fetch_assoc()) {
        $questions[] = [
            "question_id" => (int)$row["question_id"],
            "question_code" => $row["question_code"],
            "question_text" => $row["question_text"],
            "section" => $row["section"],
            "scale_min" => (int)$row["scale_min"],
            "scale_max" => (int)$row["scale_max"]
        ];
    }
    if (count($questions) !== QUESTION_COUNT) {
        throw new RuntimeException("Expected 30 assessment questions with IDs 1–30; found " . count($questions) . ".");
    }
    return $questions;
}

$userId = requireLogin();
$action = $_GET["action"] ?? "";

try {
    if ($_SERVER["REQUEST_METHOD"] === "GET" && $action === "questions") {
        $questions = getQuestions($conn);

        // Reuse the current unfinished session when the user reloads the quiz.
        $sessionId = (int)($_SESSION["eqlab_assessment_session"] ?? 0);
        if ($sessionId > 0) {
            $check = $conn->prepare(
                "SELECT session_id FROM assessment_sessions
                 WHERE session_id = ? AND user_id = ? AND is_complete = 0"
            );
            $check->bind_param("ii", $sessionId, $userId);
            $check->execute();
            $valid = $check->get_result()->num_rows === 1;
            $check->close();
            if (!$valid) {
                unset($_SESSION["eqlab_assessment_session"]);
                $sessionId = 0;
            }
        }

        if ($sessionId === 0) {
            $create = $conn->prepare(
                "INSERT INTO assessment_sessions (user_id, started_at, is_complete)
                 VALUES (?, NOW(), 0)"
            );
            $create->bind_param("i", $userId);
            if (!$create->execute()) {
                throw new RuntimeException("Could not start an assessment session.");
            }
            $sessionId = (int)$conn->insert_id;
            $create->close();
            $_SESSION["eqlab_assessment_session"] = $sessionId;
        }

        respond(["questions" => $questions, "total" => QUESTION_COUNT]);
    }

    if ($_SERVER["REQUEST_METHOD"] === "POST" && $action === "submit") {
        $sessionId = (int)($_SESSION["eqlab_assessment_session"] ?? 0);
        if ($sessionId <= 0) {
            respond(["error" => "Assessment session not found. Reload the assessment and try again."], 400);
        }

        $input = json_decode(file_get_contents("php://input"), true);
        $answers = $input["answers"] ?? null;
        if (!is_array($answers) || count($answers) !== QUESTION_COUNT) {
            respond(["error" => "Please answer all 30 questions."], 422);
        }

        $questions = getQuestions($conn);
        $answerById = [];
        foreach ($questions as $question) {
            $id = $question["question_id"];
            if (!array_key_exists((string)$id, $answers) && !array_key_exists($id, $answers)) {
                respond(["error" => "An answer is missing for question " . $id . "."], 422);
            }
            $value = $answers[(string)$id] ?? $answers[$id];
            if (!is_numeric($value) || (int)$value != $value) {
                respond(["error" => "Invalid response for question " . $id . "."], 422);
            }
            $value = (int)$value;
            if ($value < $question["scale_min"] || $value > $question["scale_max"]) {
                respond(["error" => "Response for question " . $id . " is outside the permitted scale."], 422);
            }
            $answerById[$id] = $value;
        }

        // RAW answers in question_id order 1..30 (no reordering, no client-side reverse flags).
        $modelResponses = [];
        for ($id = 1; $id <= QUESTION_COUNT; $id++) {
            $modelResponses[] = $answerById[$id];
        }
        $aiInput = ["responses" => $modelResponses];

        // Run both AI endpoints before writing the final database records.
        $scoreResult = apiPost("/evaluate-scores", $aiInput);
        $profileResult = apiPost("/generate-profile", $aiInput);

        $conn->begin_transaction();

        try {
            $verify = $conn->prepare(
                "SELECT session_id FROM assessment_sessions
                 WHERE session_id = ? AND user_id = ? AND is_complete = 0"
            );
            $verify->bind_param("ii", $sessionId, $userId);
            $verify->execute();
            if ($verify->get_result()->num_rows !== 1) {
                throw new RuntimeException("This assessment session is invalid or already completed.");
            }
            $verify->close();

            $insertResponse = $conn->prepare(
                "INSERT INTO responses (session_id, user_id, question_id, response_value, submitted_at)
                 VALUES (?, ?, ?, ?, NOW())"
            );
            foreach ($questions as $question) {
                $questionId = $question["question_id"];
                $value = $answerById[$questionId];
                $insertResponse->bind_param("iiii", $sessionId, $userId, $questionId, $value);
                if (!$insertResponse->execute()) {
                    throw new RuntimeException("Could not save answer for question " . $questionId . ".");
                }
            }
            $insertResponse->close();

            // Store model-generated facet scores and domain scores in the existing scores table.
            $insertScore = $conn->prepare(
                "INSERT INTO scores
                 (session_id, user_id, domain, facet, raw_score, normalized_score, percentile, level)
                 VALUES (?, ?, ?, ?, NULL, ?, NULL, NULL)"
            );

            foreach (($scoreResult["facet_scores"] ?? []) as $facet) {
                $domain = (string)$facet["domain"];
                $facetName = (string)$facet["name"];
                $normalized = (float)$facet["score"];
                $insertScore->bind_param("iissd", $sessionId, $userId, $domain, $facetName, $normalized);
                if (!$insertScore->execute()) {
                    throw new RuntimeException("Could not save facet score.");
                }
            }

            foreach (($scoreResult["domain_scores"] ?? []) as $domainScore) {
                $domain = (string)$domainScore["name"];
                $facetName = "";
                $normalized = (float)$domainScore["score"];
                $insertScore->bind_param("iissd", $sessionId, $userId, $domain, $facetName, $normalized);
                if (!$insertScore->execute()) {
                    throw new RuntimeException("Could not save domain score.");
                }
            }
            $insertScore->close();

            $overall = (float)$scoreResult["overall_eq"];
            $profileType = (string)($profileResult["profile_type"] ?? "not_available");
            $strengths = json_encode($profileResult["strengths"] ?? []);
            $weaknesses = json_encode($profileResult["weaknesses"] ?? []);
            $priorityFacets = json_encode($profileResult["top_priority_facets"] ?? []);
            $feedback = json_encode([
                "percentile" => $scoreResult["percentile"] ?? null,
                "confidence" => $scoreResult["confidence"] ?? null,
                "shap_explanations" => $scoreResult["shap_explanations"] ?? [],
                "archetype_probabilities" => $profileResult["archetype_probabilities"] ?? [],
                "recommended_lesson_areas" => $profileResult["recommended_lesson_areas"] ?? [],
                "recommended_actions" => $profileResult["recommended_actions"] ?? []
            ], JSON_UNESCAPED_UNICODE);

            $profileInsert = $conn->prepare(
                "INSERT INTO eq_profiles
                 (session_id, user_id, overall_score, profile_type, strengths, weaknesses, priority_facets, ai_feedback)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            );
            $profileInsert->bind_param(
                "iidsssss",
                $sessionId,
                $userId,
                $overall,
                $profileType,
                $strengths,
                $weaknesses,
                $priorityFacets,
                $feedback
            );
            if (!$profileInsert->execute()) {
                throw new RuntimeException("Could not save the AI profile.");
            }
            $profileInsert->close();

            $complete = $conn->prepare(
                "UPDATE assessment_sessions
                 SET completed_at = NOW(), is_complete = 1
                 WHERE session_id = ? AND user_id = ?"
            );
            $complete->bind_param("ii", $sessionId, $userId);
            if (!$complete->execute()) {
                throw new RuntimeException("Could not mark the assessment as complete.");
            }
            $complete->close();

            $conn->commit();
        } catch (Throwable $dbError) {
            $conn->rollback();
            throw $dbError;
        }

        unset($_SESSION["eqlab_assessment_session"]);

        respond([
            "success" => true,
            "message" => "Your 30 responses and AI assessment scores were saved.",
            "session_id" => $sessionId,
            "result" => [
                "overall_eq" => $scoreResult["overall_eq"],
                "percentile" => $scoreResult["percentile"],
                "confidence" => $scoreResult["confidence"],
                "domain_scores" => $scoreResult["domain_scores"],
                "facet_scores" => $scoreResult["facet_scores"],
                "profile" => $profileResult
            ]
        ]);
    }

    respond(["error" => "Invalid request."], 400);
} catch (Throwable $error) {
    respond(["error" => $error->getMessage()], 500);
}
?>
