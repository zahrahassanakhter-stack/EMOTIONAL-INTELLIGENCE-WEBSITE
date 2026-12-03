README for PHP

## EQLab Neural Scoring Engine - PHP Integration Guide

### 📁 PHP Client Files

```
ai_module/
├── neural_model.php      # Main PHP client class
├── example_usage.php     # Complete usage examples
└── README.md            # This file
```

---

## 🚀 Quick Start (5 Minutes)

### Step 1: Start the API Server

venv\Scripts\activate

```bash
# Terminal 1 - Start the Python API
cd /path/to/eqlab
python ml/api.py
```

Keep this running! You should see:

```
INFO:     Uvicorn running on http://0.0.0.0:8000
✓ Model loaded successfully
```

### Step 2: Include the PHP Client

```php
<?php
require_once 'ai_module/neural_model.php';

// Initialize client
$neural = new NeuralScoringClient('http://localhost:8000');

// Test connection
if ($neural->healthCheck()) {
    echo "✅ Connected to Neural Scoring Engine!\n";
}
?>
```

### Step 3: Run Examples

```bash
# Terminal 2 - Run PHP examples
cd /path/to/eqlab
php ai_module/example_usage.php
```

---

## 📚 PHP Client API

### Constructor

```php
$neural = new NeuralScoringClient(
    $baseUrl = 'http://localhost:8000',  // API endpoint
    $timeout = 30,                        // Request timeout (seconds)
    $debug = false                        // Enable debug logging
);
```

---

## 🎯 Core Functions

### Function 1: Evaluate Assessment Scores

**Input:** 45 Likert responses + reverse flags  
**Output:** Facet scores, domain scores, overall EQ, percentile, confidence, explanations

```php
$responses = [4, 3, 5, 4, 4, ...];  // 45 integers (1-5)
$isReverse = [false, false, true, ...];  // 45 booleans
$age = 28;  // Optional
$gender = 'F';  // Optional: M, F, or O

$result = $neural->evaluateScores($responses, $isReverse, $age, $gender);

// Access results
echo "Overall EQ: " . $result['overall_eq'] . "\n";
echo "Percentile: " . $result['percentile'] . "%\n";
echo "Confidence: " . ($result['confidence'] * 100) . "%\n";

// Domain scores
foreach ($result['domain_scores'] as $domain) {
    echo $domain['name'] . ": " . $domain['score'] . "\n";
}

// Facet scores
foreach ($result['facet_scores'] as $facet) {
    echo $facet['name'] . ": " . $facet['score'] . "\n";
}

// SHAP explanations
foreach ($result['shap_explanations']['emotional_regulation'] as $exp) {
    echo "Q" . $exp['question_number'] . " importance: " . $exp['importance'] . "\n";
}
```

**Helper Methods:**

```php
// Get scores as associative arrays
$facetArray = $neural->getFacetScoresArray($result);
// Returns: ['stress_resistance' => 75.23, 'optimism' => 78.45, ...]

$domainArray = $neural->getDomainScoresArray($result);
// Returns: ['emotional_regulation' => 72.45, ...]
```

---

### Function 2: Generate User Profile

**Input:** Assessment responses  
**Output:** Archetype, strengths, weaknesses, recommendations

```php
$profile = $neural->generateProfile($responses, $isReverse, $age, $gender);

echo "Profile Type: " . $profile['profile_type'] . "\n";
// Returns: 'resilient_achiever', 'empathetic_leader', etc.

// Archetype probabilities
foreach ($profile['archetype_probabilities'] as $archetype => $probability) {
    echo $archetype . ": " . ($probability * 100) . "%\n";
}

// Strengths
echo "Strengths: " . implode(', ', $profile['strengths']) . "\n";
// Returns: ['domain_emotional_regulation', 'domain_task_performance']

// Weaknesses
echo "Weaknesses: " . implode(', ', $profile['weaknesses']) . "\n";

// Priority facets for improvement
echo "Focus on: " . implode(', ', $profile['top_priority_facets']) . "\n";

// Personalized recommendations
foreach ($profile['recommended_actions'] as $action) {
    echo "- " . $action . "\n";
}
```

**Helper Methods:**

```php
// Get human-readable names
$name = $neural->getArchetypeName('resilient_achiever');
// Returns: "Resilient Achiever"

$domainName = $neural->getDomainName('domain_emotional_regulation');
// Returns: "Emotional Regulation"

$facetName = $neural->getFacetName('facet_stress_resistance');
// Returns: "Stress Resistance"
```

---

### Function 3: Track Growth

**Input:** Current vs previous scores  
**Output:** Deltas, trajectory, predictions, insights

```php
$currentScores = [
    'domain_emotional_regulation' => 75.5,
    'domain_task_performance' => 82.3,
    'overall_eq' => 75.0
];

$previousScores = [
    'domain_emotional_regulation' => 70.2,
    'domain_task_performance' => 78.1,
    'overall_eq' => 71.6
];

$growth = $neural->trackGrowth(
    $currentScores, 
    $previousScores,
    '2024-05-01',  // Current date
    '2024-04-01'   // Previous date
);

// Growth trajectory
echo "Trajectory: " . $growth['growth_trajectory'] . "\n";
// Returns: 'improving', 'stable', or 'declining'

echo "Improvement Rate: " . $growth['improvement_rate'] . "%\n";

// Score changes
foreach ($growth['domain_deltas'] as $domain => $delta) {
    echo "$domain: " . ($delta > 0 ? '+' : '') . $delta . "\n";
}

// Predictions
foreach ($growth['predicted_next_scores'] as $domain => $score) {
    echo "Predicted $domain: $score\n";
}

// Insights
foreach ($growth['insights'] as $insight) {
    echo "- $insight\n";
}
```

---

### Function 4: Adaptive Profile Update

**Input:** Profile + lesson logs + current scores  
**Output:** Updated profile status, shifts, recommendations

```php
$profileData = [
    'strengths' => ['domain_task_performance'],
    'weaknesses' => ['domain_collaboration']
];

$lessonLogs = [
    [
        'lesson_id' => 'L001',
        'target_domain' => 'domain_collaboration',
        'completed' => true,
        'completion_date' => '2024-04-15'
    ]
];

$currentScores = [
    'domain_emotional_regulation' => 75.5,
    'domain_collaboration' => 74.2  // Improved!
];

$update = $neural->adaptiveUpdate($profileData, $lessonLogs, $currentScores);

echo "Status: " . $update['updated_profile_status'] . "\n";
// Returns: 'profile_improved', 'attention_needed', or 'stable'

// Strength shifts
foreach ($update['strength_shifts'] as $shift) {
    echo "✅ " . $shift . "\n";
}

// Weakness shifts
foreach ($update['weakness_shifts'] as $shift) {
    echo "⚠️  " . $shift . "\n";
}

echo "Analysis: " . $update['justification'] . "\n";

// Next lessons
foreach ($update['recommended_next_lessons'] as $lesson) {
    echo "📚 " . $lesson . "\n";
}
```

---

## 🛠️ Utility Methods

### Error Handling

```php
$result = $neural->evaluateScores($responses, $isReverse);

if (!$result) {
    // Get error details
    $error = $neural->getLastError();
    echo "Error: " . $error['message'] . "\n";
    echo "Code: " . $error['code'] . "\n";
    echo "Time: " . $error['timestamp'] . "\n";
}
```

### Statistics

```php
$stats = $neural->getStats();

echo "Total Requests: " . $stats['requests'] . "\n";
echo "Success Rate: " . $stats['success_rate'] . "%\n";
echo "Average Response Time: " . $stats['average_time'] . "s\n";

// Reset statistics
$neural->resetStats();
```

---

## 🏗️ Assessment Builder Pattern

For multi-page assessments or progressive data collection:

```php
$builder = new AssessmentBuilder();

// Page 1: Questions 1-15
for ($i = 1; $i <= 15; $i++) {
    $response = $_POST["q{$i}"];
    $isReverse = in_array($i, [3, 6, 9, 12, 15]); // From your question bank
    $builder->addResponse($i, $response, $isReverse);
}

// Page 2: Questions 16-30
// ... (user continues later)

// Page 3: Questions 31-45 + Metadata
for ($i = 31; $i <= 45; $i++) {
    $builder->addResponse($i, $_POST["q{$i}"], $isReverse);
}
$builder->setMetadata($_POST['age'], $_POST['gender']);

// Validate completeness
if ($builder->isComplete()) {
    $result = $neural->evaluateScores(
        $builder->getResponses(),
        $builder->getReverseFlags(),
        $builder->getAge(),
        $builder->getGender()
    );
}
```

---

## 💡 Integration Examples

### Example 1: New User Assessment

```php
// After user completes 45-question form
$responses = $_POST['responses'];  // Array from form
$reverseFlags = getReverseCodingFlags();  // From your question bank

$neural = new NeuralScoringClient('http://localhost:8000');

// Get scores and profile
$scores = $neural->evaluateScores($responses, $reverseFlags, $_POST['age'], $_POST['gender']);
$profile = $neural->generateProfile($responses, $reverseFlags, $_POST['age'], $_POST['gender']);

// Save to database
$db->query("INSERT INTO user_assessments (user_id, overall_eq, percentile, profile_type, scores_json) 
            VALUES (?, ?, ?, ?, ?)",
    [$userId, $scores['overall_eq'], $scores['percentile'], 
     $profile['profile_type'], json_encode($scores)]
);

// Display results page
include 'results_template.php';
```

### Example 2: Monthly Progress Report

```php
// Get user's assessment history
$currentAssessment = $db->getLatestAssessment($userId);
$previousAssessment = $db->getAssessment($userId, date('Y-m-d', strtotime('-1 month')));

if ($previousAssessment) {
    $growth = $neural->trackGrowth(
        $currentAssessment['scores'],
        $previousAssessment['scores'],
        $currentAssessment['date'],
        $previousAssessment['date']
    );
    
    // Send email with growth report
    sendProgressEmail($userId, $growth);
    
    // Display dashboard
    echo "<h2>Your Progress</h2>";
    echo "<p class='trajectory-{$growth['growth_trajectory']}'>";
    echo "You are {$growth['growth_trajectory']}!";
    echo "</p>";
    
    foreach ($growth['insights'] as $insight) {
        echo "<div class='insight'>💡 {$insight}</div>";
    }
}
```

### Example 3: Adaptive Learning System

```php
// After user completes a lesson
$completedLesson = [
    'lesson_id' => $_POST['lesson_id'],
    'target_domain' => 'domain_collaboration',
    'completed' => true,
    'completion_date' => date('Y-m-d')
];

// Save to database
$db->saveCompletedLesson($userId, $completedLesson);

// Get all completed lessons
$allLessons = $db->getUserLessons($userId);

// Get current profile and scores
$profile = $db->getUserProfile($userId);
$scores = $db->getLatestScores($userId);

// Update profile
$update = $neural->adaptiveUpdate($profile, $allLessons, $scores);

// If profile improved, congratulate user
if ($update['updated_profile_status'] === 'profile_improved') {
    echo "<div class='success'>";
    echo "🎉 Congratulations! Your profile has improved!";
    foreach ($update['strength_shifts'] as $shift) {
        echo "<p>✅ {$shift}</p>";
    }
    echo "</div>";
}

// Show recommended next lessons
echo "<h3>Continue Your Journey</h3>";
foreach ($update['recommended_next_lessons'] as $lesson) {
    echo "<div class='lesson-card'>{$lesson}</div>";
}
```

---

## ⚙️ Configuration

### For Development (Local)

```php
$neural = new NeuralScoringClient(
    'http://localhost:8000',  // Local API
    30,                        // 30 second timeout
    true                       // Enable debug mode
);
```

### For Production (Server)

```php
$neural = new NeuralScoringClient(
    'http://internal-api-server:8000',  // Internal API endpoint
    10,                                  // Shorter timeout
    false                                // Disable debug
);
```

### Environment Variables (Recommended)

```php
// In your config.php
define('NEURAL_API_URL', getenv('NEURAL_API_URL') ?: 'http://localhost:8000');
define('NEURAL_API_TIMEOUT', getenv('NEURAL_API_TIMEOUT') ?: 30);
define('NEURAL_API_DEBUG', getenv('NEURAL_API_DEBUG') === 'true');

// Usage
$neural = new NeuralScoringClient(
    NEURAL_API_URL,
    NEURAL_API_TIMEOUT,
    NEURAL_API_DEBUG
);
```

---

## 🐛 Troubleshooting

### Issue 1: "Connection refused"

**Problem:** Cannot connect to API

**Solution:**

```bash
# Check if API is running
curl http://localhost:8000/

# If not running, start it
python ml/api.py
```

### Issue 2: "Invalid responses"

**Problem:** Validation error

**Solution:**

```php
// Ensure responses are integers 1-5
$responses = array_map('intval', $_POST['responses']);

// Ensure exactly 45 responses
if (count($responses) !== 45) {
    die("Error: Must have 45 responses");
}

// Ensure all values are 1-5
foreach ($responses as $r) {
    if ($r < 1 || $r > 5) {
        die("Error: Responses must be 1-5");
    }
}
```

### Issue 3: Timeout errors

**Problem:** Requests taking too long

**Solution:**

```php
// Increase timeout
$neural = new NeuralScoringClient('http://localhost:8000', 60);

// Or check API server performance
// API should respond in < 200ms
```

### Issue 4: "Model not found"

**Problem:** API returns 500 error about missing model

**Solution:**

```bash
# Re-run training
cd /path/to/eqlab
python ml/train.py

# Restart API
python ml/api.py
```

---

## 📊 Performance Tips

1. **Reuse client instance:**

```php
// Good: Single instance
$neural = new NeuralScoringClient('http://localhost:8000');
$result1 = $neural->evaluateScores(...);
$result2 = $neural->generateProfile(...);

// Bad: Multiple instances
$neural1 = new NeuralScoringClient('http://localhost:8000');
$result1 = $neural1->evaluateScores(...);
$neural2 = new NeuralScoringClient('http://localhost:8000');
$result2 = $neural2->generateProfile(...);
```

2. **Batch operations:**

```php
// Process multiple assessments
$results = [];
foreach ($users as $user) {
    $results[$user['id']] = $neural->evaluateScores($user['responses'], $user['reverse']);
}
```

3. **Cache results:**

```php
// Cache profile for 24 hours
$cacheKey = "profile_{$userId}";
$profile = $cache->get($cacheKey);

if (!$profile) {
    $profile = $neural->generateProfile($responses, $isReverse);
    $cache->set($cacheKey, $profile, 86400);
}
```

---

## ✅ Testing Checklist

Before deploying to production:

- [ ] API server starts without errors
- [ ] Health check passes
- [ ] Can evaluate scores (Function 1)
- [ ] Can generate profiles (Function 2)
- [ ] Can track growth (Function 3)
- [ ] Can update profiles (Function 4)
- [ ] Error handling works correctly
- [ ] Timeout is appropriate for your setup
- [ ] Debug mode is OFF in production

---

## 📞 Support

**API Issues:**

- Check API logs: Terminal running `python ml/api.py`
- Visit: http://localhost:8000/docs

**PHP Issues:**

- Enable debug mode: `$neural = new NeuralScoringClient(..., true);`
- Check PHP error logs

**Model Issues:**

- Retrain model: `python ml/train.py`
- Check model exists: `ls ml/checkpoints/best_model.pth`

---

## 🎓 Next Steps

1. Run the examples: `php ai_module/example_usage.php`
2. Integrate into your application
3. Test with real user data
4. Monitor API performance
5. Consider A/B testing vs rule-based scoring

---

Ready to revolutionize your EQ assessment platform! 🚀


