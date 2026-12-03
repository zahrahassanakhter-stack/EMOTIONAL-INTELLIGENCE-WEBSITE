
<?php
require_once __DIR__ . '/initiate.php';

// Start session if it has not already been started.
if (session_status() === PHP_SESSION_NONE) {
    session_start();
}

// Process login form.
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header("Location: login.html");
    exit();
}

$email = trim($_POST['email'] ?? '');
$password = $_POST['password'] ?? '';

if ($email === '' || $password === '') {
    echo "<script>
        alert('Please enter email and password.');
        window.location.href = 'login.html';
    </script>";
    exit();
}

// Find user by email.
$stmt = $conn->prepare(
    "SELECT user_id, full_name, email, password
     FROM users
     WHERE email = ?
     LIMIT 1"
);

if (!$stmt) {
    error_log("Login query error: " . $conn->error);
    die("A database error occurred. Please try again.");
}

$stmt->bind_param("s", $email);

if (!$stmt->execute()) {
    error_log("Login execution error: " . $stmt->error);
    die("Unable to process login. Please try again.");
}

$stmt->bind_result(
    $userId,
    $fullName,
    $userEmail,
    $hashedPassword
);

if ($stmt->fetch()) {

    if (password_verify($password, $hashedPassword)) {

        // Regenerate session ID after successful login.
        session_regenerate_id(true);

        // Store authenticated user information.
        $_SESSION['logged_in'] = true;
        $_SESSION['user_id'] = $userId;
        $_SESSION['full_name'] = $fullName;
        $_SESSION['email'] = $userEmail;

        $stmt->close();

        header("Location: aboutus.html");
        exit();

    } else {
        $stmt->close();

        echo "<script>
            alert('Incorrect password!');
            window.location.href = 'login.html';
        </script>";
        exit();
    }

} else {
    $stmt->close();

    echo "<script>
        alert('Email not found! Please register first.');
        window.location.href = 'login.html';
    </script>";
    exit();
}
?>
