## code:
<?php
/**
 * EQLab Neural Scoring Engine - PHP Client
 *
 * PHP cURL client for interfacing with the FastAPI neural scoring microservice.
 * Provides all 4 core functions: Score Evaluation, Profile Generation,
 * Growth Tracking, and Adaptive Profile Update.
 *
 * @version 1.0.0
 * @author EQLab Development Team
 * @license MIT
 */

class NeuralScoringClient {

    /**
     * @var string API base URL
     */
    private $baseUrl;

    /**
     * @var int Request timeout in seconds
     */
    private $timeout;

    /**
     * @var array Last error information
     */
    private $lastError;

    /**
     * @var bool Enable debug mode
     */
    private $debug;

    /**
     * @var array Request statistics
     */
    private $stats;

    /**
     * Constructor
     *
     * @param string $baseUrl API base URL (default: http://localhost:8000)
     * @param int $timeout Request timeout in seconds (default: 30)
     * @param bool $debug Enable debug logging (default: false)
     */
    public function __construct($baseUrl = 'http://localhost:8000', $timeout = 30, $debug = false) {
        $this->baseUrl = rtrim($baseUrl, '/');
        $this->timeout = $timeout;
        $this->debug = $debug;
        $this->lastError = null;
        $this->stats = [
            'requests' => 0,
            'successes' => 0,
            'failures' => 0,
            'total_time' => 0
        ];
    }

    /**
     * Health check - Verify API connection
     *
     * @return bool True if API is running, false otherwise
     */
    public function healthCheck() {
        $response = $this->makeRequest('GET', '/');

        if ($response && isset($response['status']) && $response['status'] === 'running') {
            return true;
        }

        return false;
    }

    /**
     * FUNCTION 1: Evaluate Assessment Scores
     *
     * Processes 30 Likert responses and returns comprehensive EQ scoring with
     * facet scores, domain scores, overall EQ, percentile ranking, confidence,
     * and SHAP-based explanations.
     *
     * @param array $responses 30 Likert responses (integers 1-5)
     * @param array $isReverse 30 boolean flags for reverse-coded questions
     * @param int|null $age User age (optional, 16-100)
     * @param string|null $gender User gender (optional, 'M', 'F', or 'O')
     * @return array|false Score evaluation results or false on failure
     *
     * @example
     * $responses = [4, 3, 5, 4, 4, ...]; // 30 integers
     * $isReverse = [false, false, true, ...]; // 5 booleans
     * $result = $neural->evaluateScores($responses, $isReverse, 28, 'F');
     * echo "Overall EQ: " . $result['overall_eq'];
     * echo "Percentile: " . $result['percentile'] . "%";
     */
    public function evaluateScores($responses, $isReverse, $age = null, $gender = null) {
        // Validate inputs
        if (!$this->validateLikertResponses($responses)) {
            $this->setError('Invalid responses: Must be 30 integers between 1-5');
            return false;
        }

        if (!$this->validateReverseFlags($isReverse)) {
            $this->setError('Invalid reverse flags: Must be 5 boolean values');
            return false;
        }

        // Build request payload
        $payload = [
            'responses' => array_map('intval', $responses),
            'is_reverse' => array_map(function($v) { return (bool)$v; }, $isReverse)
        ];

        if ($age !== null) {
            $payload['age'] = (int)$age;
        }

        if ($gender !== null) {
            $payload['gender'] = strtoupper($gender);
        }

        // Make API request
        $response = $this->makeRequest('POST', '/api/v1/evaluate-scores', $payload);

        return $response;
    }

    /**
     * FUNCTION 2: Generate User Profile
     *
     * Generates a comprehensive user profile including archetype classification,
     * strengths, weaknesses, priority facets for improvement, and personalized
     * recommendations.
     *
     * @param array $responses 30 Likert responses (integers 1-5)
     * @param array $isReverse 5 boolean flags for reverse-coded questions
     * @param int|null $age User age (optional)
     * @param string|null $gender User gender (optional)
     * @return array|false Profile data or false on failure
     *
     * @example
     * $profile = $neural->generateProfile($responses, $isReverse, 28, 'F');
     * echo "Profile Type: " . $profile['profile_type'];
     * echo "Strengths: " . implode(', ', $profile['strengths']);
     * foreach ($profile['recommended_actions'] as $action) {
     *     echo "- " . $action . "\n";
     * }
     */
    public function generateProfile($responses, $isReverse, $age = null, $gender = null) {
        // Validate inputs
        if (!$this->validateLikertResponses($responses)) {
            $this->setError('Invalid responses: Must be 30 integers between 1-5');
            return false;
        }

        if (!$this->validateReverseFlags($isReverse)) {
            $this->setError('Invalid reverse flags: Must be 5 boolean values');
            return false;
        }

        // Build request payload
        $payload = [
            'responses' => array_map('intval', $responses),
            'is_reverse' => array_map(function($v) { return (bool)$v; }, $isReverse)
        ];

        if ($age !== null) {
            $payload['age'] = (int)$age;
        }

        if ($gender !== null) {
            $payload['gender'] = strtoupper($gender);
        }

        // Make API request
        $response = $this->makeRequest('POST', '/api/v1/generate-profile', $payload);

        return $response;
    }

    /**
     * FUNCTION 3: Track Growth Between Sessions
     *
     * Tracks user progress between two assessment sessions, providing score deltas,
     * growth trajectory classification, predicted next scores, and actionable insights.
     *
     * @param array $currentScores Current session scores (domain_* keys)
     * @param array $previousScores Previous session scores (domain_* keys)
     * @param string $currentDate Current session date (YYYY-MM-DD)
     * @param string $previousDate Previous session date (YYYY-MM-DD)
     * @return array|false Growth tracking data or false on failure
     *
     * @example
     * $current = [
     *     'domain_emotional_regulation' => 75.5,
     *     'domain_task_performance' => 82.3,
     *     'overall_eq' => 75.0
     * ];
     * $previous = [
     *     'domain_emotional_regulation' => 70.2,
     *     'domain_task_performance' => 78.1,
     *     'overall_eq' => 71.6
     * ];
     * $growth = $neural->trackGrowth($current, $previous, '2024-05-01', '2024-04-01');
     * echo "Trajectory: " . $growth['growth_trajectory'];
     * echo "Improvement: " . $growth['improvement_rate'] . "%";
     */
    public function trackGrowth($currentScores, $previousScores, $currentDate, $previousDate) {
        // Build request payload
        $payload = [
            'current_scores' => $currentScores,
            'previous_scores' => $previousScores,
            'session_date_current' => $currentDate,
            'session_date_previous' => $previousDate
        ];

        // Make API request
        $response = $this->makeRequest('POST', '/api/v1/track-growth', $payload);

        return $response;
    }

    /**
     * FUNCTION 4: Adaptive Profile Update
     *
     * Updates user profile based on completed lessons and current scores,
     * identifying strength/weakness shifts and recommending next learning steps.
     *
     * @param array $profileData Existing profile data with strengths/weaknesses
     * @param array $lessonLogs Array of lesson completion logs
     * @param array $currentScores Current domain scores
     * @return array|false Updated profile data or false on failure
     *
     * @example
     * $profile = ['strengths' => ['domain_task_performance'], 'weaknesses' => ['domain_collaboration']];
     * $lessons = [
     *     ['lesson_id' => 'L001', 'target_domain' => 'domain_collaboration', 'completed' => true, 'completion_date' => '2024-04-15']
     * ];
     * $scores = ['domain_emotional_regulation' => 75.5, 'domain_collaboration' => 74.2];
     * $update = $neural->adaptiveUpdate($profile, $lessons, $scores);
     * echo "Status: " . $update['updated_profile_status'];
     */
    public function adaptiveUpdate($profileData, $lessonLogs, $currentScores) {
        // Build request payload
        $payload = [
            'profile_data' => $profileData,
            'lesson_completion_logs' => $lessonLogs,
            'current_scores' => $currentScores
        ];

        // Make API request
        $response = $this->makeRequest('POST', '/api/v1/adaptive-update', $payload);

        return $response;
    }

    /**
     * Get formatted facet scores as associative array
     *
     * @param array $evaluationResult Result from evaluateScores()
     * @return array Facet name => score mapping
     */
    public function getFacetScoresArray($evaluationResult) {
        if (!isset($evaluationResult['facet_scores'])) {
            return [];
        }

        $facets = [];
        foreach ($evaluationResult['facet_scores'] as $facet) {
            $facets[$facet['name']] = $facet['score'];
        }

        return $facets;
    }

    /**
     * Get formatted domain scores as associative array
     *
     * @param array $evaluationResult Result from evaluateScores()
     * @return array Domain name => score mapping
     */
    public function getDomainScoresArray($evaluationResult) {
        if (!isset($evaluationResult['domain_scores'])) {
            return [];
        }

        $domains = [];
        foreach ($evaluationResult['domain_scores'] as $domain) {
            $domains[$domain['name']] = $domain['score'];
        }

        return $domains;
    }

    /**
     * Get human-readable archetype name
     *
     * @param string $archetype Machine archetype identifier
     * @return string Human-readable name
     */
    public function getArchetypeName($archetype) {
        $names = [
            'empathetic_leader' => 'Empathetic Leader',
            'resilient_achiever' => 'Resilient Achiever',
            'creative_innovator' => 'Creative Innovator',
            'team_harmony_specialist' => 'Team Harmony Specialist',
            'disciplined_individualist' => 'Disciplined Individualist',
            'social_navigator' => 'Social Navigator',
            'emotionally_developing' => 'Emotionally Developing'
        ];

        return isset($names[$archetype]) ? $names[$archetype] : ucwords(str_replace('_', ' ', $archetype));
    }

    /**
     * Get human-readable domain name
     *
     * @param string $domain Machine domain identifier
     * @return string Human-readable name
     */
    public function getDomainName($domain) {
        $cleaned = str_replace('domain_', '', $domain);
        return ucwords(str_replace('_', ' ', $cleaned));
    }

    /**
     * Get human-readable facet name
     *
     * @param string $facet Machine facet identifier
     * @return string Human-readable name
     */
    public function getFacetName($facet) {
        $cleaned = str_replace('facet_', '', $facet);
        return ucwords(str_replace('_', ' ', $cleaned));
    }

    /**
     * Get last error information
     *
     * @return array|null Error details or null if no error
     */
    public function getLastError() {
        return $this->lastError;
    }

    /**
     * Get request statistics
     *
     * @return array Statistics including request count, success/failure rates, avg time
     */
    public function getStats() {
        $stats = $this->stats;
        $stats['success_rate'] = $stats['requests'] > 0
            ? round(($stats['successes'] / $stats['requests']) * 100, 2)
            : 0;
        $stats['average_time'] = $stats['requests'] > 0
            ? round($stats['total_time'] / $stats['requests'], 3)
            : 0;

        return $stats;
    }

    /**
     * Reset statistics
     */
    public function resetStats() {
        $this->stats = [
            'requests' => 0,
            'successes' => 0,
            'failures' => 0,
            'total_time' => 0
        ];
    }

    // ========================================================================
    // PRIVATE HELPER METHODS
    // ========================================================================

    /**
     * Make HTTP request to API
     *
     * @param string $method HTTP method (GET, POST)
     * @param string $endpoint API endpoint
     * @param array|null $data Request payload
     * @return array|false Response data or false on failure
     */
    private function makeRequest($method, $endpoint, $data = null) {
        $startTime = microtime(true);
        $this->stats['requests']++;

        $url = $this->baseUrl . $endpoint;

        if ($this->debug) {
            error_log("NeuralScoringClient: {$method} {$url}");
            if ($data) {
                error_log("Payload: " . json_encode($data));
            }
        }

        // Initialize cURL
        $ch = curl_init($url);

        // Set common options
        curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
        curl_setopt($ch, CURLOPT_TIMEOUT, $this->timeout);
        curl_setopt($ch, CURLOPT_CONNECTTIMEOUT, 10);

        // Set headers
        $headers = [
            'Content-Type: application/json',
            'Accept: application/json'
        ];
        curl_setopt($ch, CURLOPT_HTTPHEADER, $headers);

        // Set method-specific options
        if ($method === 'POST') {
            curl_setopt($ch, CURLOPT_POST, true);
            if ($data) {
                curl_setopt($ch, CURLOPT_POSTFIELDS, json_encode($data));
            }
        }

        // Execute request
        $response = curl_exec($ch);
        $httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
        $error = curl_error($ch);
        $errorNo = curl_errno($ch);

        curl_close($ch);

        // Record execution time
        $executionTime = microtime(true) - $startTime;
        $this->stats['total_time'] += $executionTime;

        if ($this->debug) {
            error_log("Response code: {$httpCode}, Time: {$executionTime}s");
        }

        // Handle cURL errors
        if ($errorNo !== 0) {
            $this->stats['failures']++;
            $this->setError("cURL error ({$errorNo}): {$error}");
            return false;
        }

        // Handle HTTP errors
        if ($httpCode < 200 || $httpCode >= 300) {
            $this->stats['failures']++;
            $errorData = json_decode($response, true);
            $errorMessage = isset($errorData['detail']) ? $errorData['detail'] : "HTTP {$httpCode}";
            $this->setError($errorMessage, $httpCode);
            return false;
        }

        // Parse response
        $decoded = json_decode($response, true);

        if (json_last_error() !== JSON_ERROR_NONE) {
            $this->stats['failures']++;
            $this->setError('Invalid JSON response: ' . json_last_error_msg());
            return false;
        }

        $this->stats['successes']++;
        $this->lastError = null;

        return $decoded;
    }

    /**
     * Validate Likert scale responses
     *
     * @param array $responses Response array
     * @return bool True if valid
     */
    private function validateLikertResponses($responses) {
        if (!is_array($responses) || count($responses) !== 30) {
            return false;
        }

        foreach ($responses as $response) {
            if (!is_numeric($response) || $response < 1 || $response > 5) {
                return false;
            }
        }

        return true;
    }

    /**
     * Validate reverse coding flags
     *
     * @param array $flags Flag array
     * @return bool True if valid
     */
    private function validateReverseFlags($flags) {
        if (!is_array($flags) || count($flags) !== 5) {
            return false;
        }

        return true; // Type coercion handles boolean validation
    }

    /**
     * Set last error
     *
     * @param string $message Error message
     * @param int|null $code Error code
     */
    private function setError($message, $code = null) {
        $this->lastError = [
            'message' => $message,
            'code' => $code,
            'timestamp' => date('Y-m-d H:i:s')
        ];

        if ($this->debug) {
            error_log("NeuralScoringClient Error: {$message}");
        }
    }
}

/**
 * Helper class for building assessment payloads
 */
class AssessmentBuilder {

    private $responses = [];
    private $reverseFlags = [];
    private $age = null;
    private $gender = null;

    /**
     * Add a response
     *
     * @param int $questionNumber Question number (1-30)
     * @param int $response Likert response (1-5)
     * @param bool $isReverse Is reverse-coded
     * @return self For method chaining
     */
    public function addResponse($questionNumber, $response, $isReverse = false) {
        $this->responses[$questionNumber - 1] = (int)$response;
        $this->reverseFlags[$questionNumber - 1] = (bool)$isReverse;
        return $this;
    }

    /**
     * Set user metadata
     *
     * @param int $age User age
     * @param string $gender User gender
     * @return self For method chaining
     */
    public function setMetadata($age, $gender) {
        $this->age = (int)$age;
        $this->gender = strtoupper($gender);
        return $this;
    }

    /**
     * Get responses array
     *
     * @return array
     */
    public function getResponses() {
        ksort($this->responses);
        return array_values($this->responses);
    }

    /**
     * Get reverse flags array
     *
     * @return array
     */
    public function getReverseFlags() {
        ksort($this->reverseFlags);
        return array_values($this->reverseFlags);
    }

    /**
     * Get age
     *
     * @return int|null
     */
    public function getAge() {
        return $this->age;
    }

    /**
     * Get gender
     *
     * @return string|null
     */
    public function getGender() {
        return $this->gender;
    }

    /**
     * Validate completeness
     *
     * @return bool True if all 30 questions answered
     */
    public function isComplete() {
        return count($this->responses) === 30 && count($this->reverseFlags) === 30;
    }
}

?>


