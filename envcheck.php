<?php
// envcheck.php - TEMPORARY. Put it in the same folder as ai-lessons.php and practice_quiz.php,
// open it in the browser, read the result, then DELETE it. It never prints the key itself.
header('Content-Type: text/plain; charset=utf-8');

$env = getenv('GEMINI_API_KEY');
echo $env
    ? 'Environment variable GEMINI_API_KEY: SET (' . strlen($env) . " characters)\n"
    : "Environment variable GEMINI_API_KEY: MISSING (Apache cannot see it)\n";
echo 'cURL extension: ' . (function_exists('curl_init') ? 'enabled' : 'DISABLED') . "\n\n";

$paths = [
    'ai-lessons.php reads this file          ' => __DIR__ . DIRECTORY_SEPARATOR . 'gemini_config.php',
    'practice_quiz.php tries this file first ' => dirname(__DIR__, 2) . DIRECTORY_SEPARATOR . 'gemini_config.php',
    'practice_quiz.php tries this file second' => dirname(__DIR__, 3) . DIRECTORY_SEPARATOR . 'gemini_config.php',
];

foreach ($paths as $label => $path) {
    echo $label . ': ' . $path . "\n";
    if (!is_file($path)) {
        echo "   not found\n\n";
        continue;
    }
    $cfg = require $path;
    $src = (string)file_get_contents($path);
    $hard = preg_match("/'api_key'\s*=>\s*(?:getenv\([^)]*\)\s*\?:\s*)?'[^']+'/", $src) === 1;
    echo '   model: ' . ($cfg['model'] ?? '(none)') . "\n";
    echo '   key when used: ' . (!empty($cfg['api_key']) ? 'present' : 'EMPTY') . "\n";
    echo '   hard-coded key written in the file: ' . ($hard ? 'YES - remove it' : 'no') . "\n\n";
}

echo "Reminder: practice_quiz.php uses the first of its two files that exists.\n";
echo "Delete envcheck.php when you are done.\n";
