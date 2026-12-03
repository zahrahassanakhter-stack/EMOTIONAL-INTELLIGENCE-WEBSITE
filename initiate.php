<?php
// Shared session and MySQL connection for EQLab PHP pages.
if (session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}

mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);

$servername = "localhost";
$username = "root";
$password = "";
$database = "updated-eq-db";

try {
    $conn = new mysqli($servername, $username, $password, $database);
    $conn->set_charset("utf8mb4");
} catch (mysqli_sql_exception $e) {
    error_log("EQLab database connection error: " . $e->getMessage());
    http_response_code(500);
    exit("Database connection failed. Please check the XAMPP MySQL service and database configuration.");
}
?>
