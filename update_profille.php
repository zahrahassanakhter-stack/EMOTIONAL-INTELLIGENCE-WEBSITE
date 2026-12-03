<?php
declare(strict_types=1);

/**
 * save_profile.php - saves name, age, gender and an optional profile picture.
 * Email is NOT editable here (any "email" field sent by a client is ignored).
 * The picture is re-encoded to a 320x320 JPEG, stored as uploads/avatars/user_<id>.jpg and
 * is only served to its owner through avatar.php.
 */

require_once __DIR__ . '/initiate.php';
if (session_status() !== PHP_SESSION_ACTIVE) {
    session_start();
}
header('Content-Type: application/json; charset=utf-8');

const AVATAR_DIR = __DIR__ . '/uploads/avatars';
const AVATAR_MAX_BYTES = 2 * 1024 * 1024;   // 2 MB
const AVATAR_MAX_PIXELS = 16000000;         // protects server memory when decoding
const AVATAR_SIZE = 320;

function profileRespond(array $data, int $status = 200): never {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function avatarFile(int $userId): string {
    return AVATAR_DIR . '/user_' . $userId . '.jpg';
}

function ensureAvatarDir(): void {
    if (!is_dir(AVATAR_DIR) && !mkdir(AVATAR_DIR, 0755, true) && !is_dir(AVATAR_DIR)) {
        throw new RuntimeException('Could not create the uploads folder.');
    }
    $guard = AVATAR_DIR . '/.htaccess';
    if (!is_file($guard)) {
        // Block direct URL access; avatar.php reads the file from disk for its owner only.
        @file_put_contents($guard, "Options -Indexes\nRequire all denied\n");
    }
}

/** Validates the uploaded picture and returns the path of a re-encoded temporary JPEG. */
function processAvatarUpload(array $file, int $userId): string {
    $err = $file['error'] ?? UPLOAD_ERR_NO_FILE;
    if ($err === UPLOAD_ERR_INI_SIZE || $err === UPLOAD_ERR_FORM_SIZE) {
        throw new InvalidArgumentException('The picture is too large (maximum 2 MB).');
    }
    if ($err !== UPLOAD_ERR_OK) {
        throw new InvalidArgumentException('The picture could not be uploaded. Please try again.');
    }
    if ((int)($file['size'] ?? 0) > AVATAR_MAX_BYTES) {
        throw new InvalidArgumentException('The picture is too large (maximum 2 MB).');
    }
    $tmpName = (string)($file['tmp_name'] ?? '');
    if (!is_uploaded_file($tmpName)) {
        throw new InvalidArgumentException('Invalid upload.');
    }
    if (!extension_loaded('gd')) {
        throw new RuntimeException('The PHP GD extension is not enabled (enable extension=gd in php.ini and restart Apache).');
    }

    $info = @getimagesize($tmpName);
    if ($info === false) {
        throw new InvalidArgumentException('That file is not a valid image.');
    }
    $width = (int)$info[0];
    $height = (int)$info[1];
    $type = (int)$info[2];
    if ($width < 1 || $height < 1 || $width * $height > AVATAR_MAX_PIXELS) {
        throw new InvalidArgumentException('The picture dimensions are too large. Please choose a smaller photo.');
    }

    $src = false;
    if ($type === IMAGETYPE_JPEG) {
        $src = @imagecreatefromjpeg($tmpName);
    } elseif ($type === IMAGETYPE_PNG) {
        $src = @imagecreatefrompng($tmpName);
    } elseif ($type === IMAGETYPE_WEBP && function_exists('imagecreatefromwebp')) {
        $src = @imagecreatefromwebp($tmpName);
    } else {
        throw new InvalidArgumentException('Please upload a JPG, PNG or WebP picture.');
    }
    if ($src === false) {
        throw new InvalidArgumentException('The picture could not be read.');
    }

    // Phone photos: respect the EXIF rotation.
    if ($type === IMAGETYPE_JPEG && function_exists('exif_read_data')) {
        $exif = @exif_read_data($tmpName);
        $orientation = is_array($exif) ? (int)($exif['Orientation'] ?? 1) : 1;
        $rotation = [3 => 180, 6 => -90, 8 => 90][$orientation] ?? 0;
        if ($rotation !== 0) {
            $rotated = imagerotate($src, $rotation, 0);
            if ($rotated !== false) {
                $src = $rotated;
            }
        }
    }

    // Centre-crop to a square and shrink.
    $sw = imagesx($src);
    $sh = imagesy($src);
    $side = min($sw, $sh);
    $sx = intdiv($sw - $side, 2);
    $sy = intdiv($sh - $side, 2);
    $dst = imagecreatetruecolor(AVATAR_SIZE, AVATAR_SIZE);
    imagefill($dst, 0, 0, imagecolorallocate($dst, 255, 255, 255)); // white behind transparent PNGs
    imagecopyresampled($dst, $src, 0, 0, $sx, $sy, AVATAR_SIZE, AVATAR_SIZE, $side, $side);

    $tmp = AVATAR_DIR . '/tmp_' . $userId . '_' . bin2hex(random_bytes(4)) . '.jpg';
    if (!imagejpeg($dst, $tmp, 85)) {
        throw new RuntimeException('Could not save the picture.');
    }
    return $tmp;
}

/* ------------------------------------------------------------------ */

if (empty($_SESSION['logged_in']) || empty($_SESSION['user_id'])) {
    profileRespond(['success' => false, 'message' => 'Please log in again.'], 401);
}
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    profileRespond(['success' => false, 'message' => 'Invalid request.'], 405);
}
$userId = (int)$_SESSION['user_id'];

// A file bigger than post_max_size makes PHP drop the whole form (including the token).
if (empty($_POST) && (int)($_SERVER['CONTENT_LENGTH'] ?? 0) > 0) {
    profileRespond(['success' => false, 'message' => 'The upload was too large. Please choose a smaller picture (maximum 2 MB).'], 413);
}

$expected = (string)($_SESSION['eqlab_csrf'] ?? '');
$token = (string)($_POST['csrf_token'] ?? '');
if ($expected === '' || !hash_equals($expected, $token)) {
    profileRespond(['success' => false, 'message' => 'Your page session expired. Reload the dashboard and try again.'], 403);
}

$tmpAvatar = null;
try {
    $fullName = trim((string)($_POST['full_name'] ?? ''));
    if ($fullName === '' || mb_strlen($fullName) > 100) {
        throw new InvalidArgumentException('Please enter your name (up to 100 characters).');
    }

    $ageRaw = trim((string)($_POST['age'] ?? ''));
    $age = null;
    if ($ageRaw !== '') {
        if (!ctype_digit($ageRaw) || (int)$ageRaw < 1 || (int)$ageRaw > 120) {
            throw new InvalidArgumentException('Age must be a number between 1 and 120.');
        }
        $age = (int)$ageRaw;
    }

    $genderRaw = trim((string)($_POST['gender'] ?? ''));
    $gender = null;
    if ($genderRaw !== '') {
        if (!in_array($genderRaw, ['Male', 'Female', 'Other'], true)) {
            throw new InvalidArgumentException('Please choose a valid gender option.');
        }
        $gender = $genderRaw;
    }

    $upload = $_FILES['picture'] ?? null;
    $hasUpload = is_array($upload) && ((int)($upload['error'] ?? UPLOAD_ERR_NO_FILE)) !== UPLOAD_ERR_NO_FILE;
    $removePicture = ($_POST['remove_picture'] ?? '') === '1';

    if ($hasUpload) {
        ensureAvatarDir();
        $tmpAvatar = processAvatarUpload($upload, $userId);
    }

    $stmt = $conn->prepare('UPDATE users SET full_name = ?, age = ?, gender = ? WHERE user_id = ?');
    $stmt->bind_param('sisi', $fullName, $age, $gender, $userId);
    $stmt->execute();
    $stmt->close();

    if ($tmpAvatar !== null) {
        if (!rename($tmpAvatar, avatarFile($userId))) {
            throw new RuntimeException('Could not store the picture.');
        }
        $tmpAvatar = null;
    } elseif ($removePicture && is_file(avatarFile($userId))) {
        @unlink(avatarFile($userId));
    }

    $sel = $conn->prepare('SELECT full_name, email, age, gender FROM users WHERE user_id = ? LIMIT 1');
    $sel->bind_param('i', $userId);
    $sel->execute();
    $user = $sel->get_result()->fetch_assoc();
    $sel->close();

    $file = avatarFile($userId);
    profileRespond([
        'success' => true,
        'message' => 'Profile updated.',
        'user' => [
            'full_name' => (string)$user['full_name'],
            'email' => (string)$user['email'],
            'age' => $user['age'] === null ? '' : (int)$user['age'],
            'gender' => (string)($user['gender'] ?? '')
        ],
        'avatar_url' => is_file($file) ? 'avatar.php?v=' . filemtime($file) : ''
    ]);
} catch (InvalidArgumentException $e) {
    if ($tmpAvatar !== null && is_file($tmpAvatar)) {
        @unlink($tmpAvatar);
    }
    profileRespond(['success' => false, 'message' => $e->getMessage()], 422);
} catch (Throwable $e) {
    if ($tmpAvatar !== null && is_file($tmpAvatar)) {
        @unlink($tmpAvatar);
    }
    error_log('EQLab save_profile error: ' . $e->getMessage());
    profileRespond(['success' => false, 'message' => 'Could not save your profile. Check the PHP error log.'], 500);
}
