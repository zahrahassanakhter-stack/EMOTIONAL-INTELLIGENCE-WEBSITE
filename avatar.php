<?php
declare(strict_types=1);

/** avatar.php - streams the logged-in user's own profile picture (nobody else's). */

require_once __DIR__ . '/initiate.php';
if (session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}

if (empty($_SESSION['logged_in']) || empty($_SESSION['user_id'])) {
    http_response_code(401);
    exit;
}

$path = __DIR__ . '/uploads/profile_pictures/' . (int)$_SESSION['user_id'] . '.jpg';
if (!is_file($path)) {
    http_response_code(404);
    exit;
}

header('Content-Type: image/jpeg');
header('Content-Length: ' . (string)filesize($path));
header('Cache-Control: private, max-age=0, must-revalidate');
header('X-Content-Type-Options: nosniff');
readfile($path);
