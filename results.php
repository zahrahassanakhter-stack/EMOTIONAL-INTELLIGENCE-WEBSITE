<?php
declare(strict_types=1);
require_once __DIR__ . '/initiate.php';

if (empty($_SESSION['logged_in']) || empty($_SESSION['user_id'])) {
    header('Location: login.html');
    exit;
}
$userId = (int)$_SESSION['user_id'];
$sessionId = filter_input(INPUT_GET, 'session', FILTER_VALIDATE_INT);
if (!$sessionId || $sessionId < 1) {
    http_response_code(400);
    exit('A valid assessment session is required.');
}

function h($value): string {
    return htmlspecialchars((string)$value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}
function decodeList($value): array {
    $decoded = json_decode((string)$value, true);
    return is_array($decoded) ? $decoded : [];
}
function labelFor(string $key): string {
    $labels = [
        'emotional_regulation' => 'Emotional Regulation',
        'task_performance' => 'Task Performance',
        'collaboration' => 'Collaboration',
        'open_mindedness' => 'Open-Mindedness',
        'engagement_with_others' => 'Engagement with Others'
    ];
    return $labels[$key] ?? ucwords(str_replace('_', ' ', $key));
}

$sessionStmt = $conn->prepare('SELECT session_id, completed_at FROM assessment_sessions WHERE session_id = ? AND user_id = ? AND is_complete = 1 LIMIT 1');
$sessionStmt->bind_param('ii', $sessionId, $userId);
$sessionStmt->execute();
$assessment = $sessionStmt->get_result()->fetch_assoc();
$sessionStmt->close();
if (!$assessment) {
    http_response_code(404);
    exit('Assessment not found, not completed, or not accessible from this account.');
}

$profileStmt = $conn->prepare('SELECT overall_score, profile_type, strengths, weaknesses, priority_facets, ai_feedback FROM eq_profiles WHERE session_id = ? AND user_id = ? LIMIT 1');
$profileStmt->bind_param('ii', $sessionId, $userId);
$profileStmt->execute();
$profile = $profileStmt->get_result()->fetch_assoc();
$profileStmt->close();
if (!$profile) {
    http_response_code(404);
    exit('No AI profile is saved for this assessment.');
}

$scoreStmt = $conn->prepare("SELECT domain, facet, normalized_score FROM scores WHERE session_id = ? AND user_id = ? ORDER BY (facet = '') DESC, domain ASC, facet ASC");
$scoreStmt->bind_param('ii', $sessionId, $userId);
$scoreStmt->execute();
$scoreRows = $scoreStmt->get_result();
$domains = [];
$facets = [];
while ($row = $scoreRows->fetch_assoc()) {
    $score = $row['normalized_score'] === null ? null : (float)$row['normalized_score'];
    if ((string)$row['facet'] === '') {
        $domains[] = ['key' => (string)$row['domain'], 'label' => labelFor((string)$row['domain']), 'score' => $score];
    } else {
        $facets[] = ['domain' => (string)$row['domain'], 'facet' => (string)$row['facet'], 'score' => $score];
    }
}
$scoreStmt->close();

$strengths = decodeList($profile['strengths']);
$weaknesses = decodeList($profile['weaknesses']);
$feedback = json_decode((string)$profile['ai_feedback'], true);
if (!is_array($feedback)) $feedback = [];
$lessonAreas = is_array($feedback['recommended_lesson_areas'] ?? null) ? $feedback['recommended_lesson_areas'] : [];
$actions = is_array($feedback['recommended_actions'] ?? null) ? $feedback['recommended_actions'] : [];
$overall = $profile['overall_score'] === null ? null : (float)$profile['overall_score'];
$chartLabels = array_column($domains, 'label');
$chartValues = array_map(static fn($d) => $d['score'], $domains);
?>
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Assessment Results | EQLab</title>
  <link rel="stylesheet" href="style.css">
  <link rel="stylesheet" href="results.css">
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
</head>
<body class="results-page">
<header class="results-nav">
 
    <div class="dbheading">
      <img src="images/logo.png" alt="EQLab logo">
      <h3>EQLab</h3>
    </div>

</header>
<main class="results-wrap">
  <div class="results-heading">
    <p class="eyebrow">YOUR ASSESSMENT</p>
    <h1>Your Emotional Skills Profile</h1>
    <p>Completed <?= h($assessment['completed_at'] ?? '') ?></p>
  </div>

  <section class="results-hero">
    <div class="overall-number">
      <span><?= $overall === null ? '—' : h(number_format($overall, 1)) ?></span>
      <small>Overall model score / 100</small>
    </div>
    <div class="profile-summary">
      <h2><?= h(labelFor((string)$profile['profile_type'])) ?></h2>
      <p>This profile is generated from your questionnaire responses by the current EQLab model. It is a learning aid, not a clinical or diagnostic assessment.</p>
      <span class="assessment-id">Assessment #<?= (int)$sessionId ?></span>
    </div>
  </section>

  <section class="results-card">
    <h2>Five-domain breakdown</h2>
    <?php if (!$domains): ?>
      <p class="muted">No domain scores were saved for this assessment.</p>
    <?php else: ?>
      <div class="domain-layout">
        <div class="domain-bars">
          <?php foreach ($domains as $domain): ?>
            <div class="domain-score-row">
              <div class="domain-score-label"><strong><?= h($domain['label']) ?></strong><span><?= $domain['score'] === null ? 'Not available' : h(number_format($domain['score'], 1) . '/100') ?></span></div>
              <div class="score-track"><div class="score-fill" style="width:<?= $domain['score'] === null ? 0 : max(0, min(100, $domain['score'])) ?>%"></div></div>
            </div>
          <?php endforeach; ?>
        </div>
        <div class="radar-wrap"><canvas id="domainRadar" aria-label="Radar chart of the five domain scores"></canvas></div>
      </div>
    <?php endif; ?>
  </section>

  <div class="results-two-col">
    <section class="results-card">
      <h2>Current strengths</h2>
      <?php if ($strengths): ?><ul class="tag-list strengths-list"><?php foreach ($strengths as $item): ?><li><?= h(labelFor((string)$item)) ?></li><?php endforeach; ?></ul>
      <?php else: ?><p class="muted">No strengths were returned by the profile endpoint.</p><?php endif; ?>
    </section>
    <section class="results-card">
      <h2>Areas to develop</h2>
      <?php if ($weaknesses): ?><ul class="tag-list development-list"><?php foreach ($weaknesses as $item): ?><li><?= h(labelFor((string)$item)) ?></li><?php endforeach; ?></ul>
      <?php else: ?><p class="muted">No development areas were returned by the profile endpoint.</p><?php endif; ?>
    </section>
  </div>

  <?php if ($facets): ?>
  <section class="results-card">
    <h2>Facet scores</h2>
    <p class="muted">Facet values are the model's outputs for the more specific skill areas.</p>
    <div class="facet-grid">
      <?php foreach ($facets as $facet): ?>
        <div class="facet-item"><span><?= h(labelFor($facet['facet'])) ?></span><strong><?= $facet['score'] === null ? '—' : h(number_format($facet['score'], 1)) ?></strong></div>
      <?php endforeach; ?>
    </div>
  </section>
  <?php endif; ?>

  <?php if ($lessonAreas): ?>
  <section class="results-card">
    <h2>Recommended learning areas</h2>
    <div class="recommendation-list">
      <?php foreach ($lessonAreas as $area): if (!is_array($area)) continue; ?>
        <article class="recommendation-item">
          <div class="recommendation-rank"><?= (int)($area['priority'] ?? 0) ?></div>
          <div><h3><?= h($area['domain_label'] ?? labelFor((string)($area['domain'] ?? ''))) ?></h3>
            <?php if (!empty($area['focus'])): ?><p><?= h($area['focus']) ?></p><?php endif; ?>
            <?php if (!empty($area['reason'])): ?><p class="muted"><?= h($area['reason']) ?></p><?php endif; ?>
            <?php if (!empty($area['suggested_level'])): ?><small>Suggested lesson starting level: <?= h($area['suggested_level']) ?></small><?php endif; ?>
          </div>
        </article>
      <?php endforeach; ?>
    </div>
  </section>
  <?php endif; ?>

  <?php if ($actions): ?>
  <section class="results-card">
    <h2>Suggested actions</h2>
    <ul class="action-list"><?php foreach ($actions as $action): ?><li><?= h($action) ?></li><?php endforeach; ?></ul>
  </section>
  <?php endif; ?>

  <p class="method-note">Interpretation note: the model scores and suggested lesson levels are system outputs.</p>
  <div class="results-actions"><a class="results-primary" href="dashboard.html">Back to dashboard</a><a class="results-secondary" href="AIQuiz.html">Take assessment again</a></div>
</main>
<script>
const domainLabels = <?= json_encode($chartLabels, JSON_HEX_TAG | JSON_HEX_APOS | JSON_HEX_AMP | JSON_HEX_QUOT) ?>;
const domainValues = <?= json_encode($chartValues) ?>;
const radar = document.getElementById('domainRadar');
if (radar && domainLabels.length) {
  new Chart(radar, { type: 'radar', data: { labels: domainLabels, datasets: [{ label: 'Model score', data: domainValues, fill: true, backgroundColor: 'rgba(69, 125, 91, .16)', borderColor: '#457d5b', pointBackgroundColor: '#457d5b' }] }, options: { responsive: true, maintainAspectRatio: true, scales: { r: { min: 0, max: 100, ticks: { stepSize: 20 } } }, plugins: { legend: { display: false } } } });
}
</script>
</body>
</html>
