<?php
// gemini_config.php - server-side settings for AI lesson generation.
// NEVER put the API key in this file, in JavaScript/HTML, or on GitHub.
// Set a Windows environment variable instead (Command Prompt as Administrator):
//     setx GEMINI_API_KEY "your-key" /M
// then close and reopen the XAMPP Control Panel and start Apache again.

return [
    // Empty string when the variable is missing: the calling code must treat
    // an empty key as "AI lessons are not configured" and show a friendly message.
    'api_key'        => getenv('GEMINI_API_KEY') ?: '',

    // Model names change often. List the IDs your key can use at
    // https://generativelanguage.googleapis.com/v1beta/models?key=YOUR_KEY
    // (pick one whose supportedGenerationMethods includes generateContent),
    // then edit this one line. 'gemini-flash-latest' is Google's moving alias.
    'model'          => 'gemini-3.6-flash',
    'endpoint_base'  => 'https://generativelanguage.googleapis.com/v1beta/models/',

    'timeout'        => 60,   // seconds to wait for Gemini
    'cooldown'       => 20,   // seconds between two generations by the same login session
    'lessons_count'  => 3,    // one lesson for each of the lowest-scoring domains

    // Display/difficulty labels are only used when scores.level is empty (scores are 0-100).
    // Keep these identical to LEVEL_BANDS in ml/api.py (40 and 65).
    'level_low_below'  => 40,
    'level_high_from'  => 65,

    // XAMPP/Windows: if cURL says "SSL certificate problem", download cacert.pem and set the path
    // here (e.g. 'C:\\xampp\\php\\extras\\ssl\\cacert.pem') or in php.ini (curl.cainfo). Keep ssl_verify true.
    'ssl_verify'     => true,
    'cainfo'         => '',

    'debug'          => false, // true = include technical detail in error replies (development only)
];