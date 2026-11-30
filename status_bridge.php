<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store, no-cache, must-revalidate, max-age=0');
header('Pragma: no-cache');

// Same-machine bridge: avoid relying on Apache ProxyPass for the health request.
$target = 'http://127.0.0.1:5000/health';
$body = false;
$status = 502;

if (function_exists('curl_init')) {
    $ch = curl_init($target);
    curl_setopt_array($ch, [
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT => 10,
        CURLOPT_HTTPHEADER => ['Accept: application/json'],
    ]);
    $body = curl_exec($ch);
    if ($body !== false) {
        $status = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    }
    curl_close($ch);
} else {
    $context = stream_context_create([
        'http' => [
            'method' => 'GET',
            'timeout' => 10,
            'ignore_errors' => true,
            'header' => "Accept: application/json\r\n",
        ],
    ]);
    $body = @file_get_contents($target, false, $context);
    if ($body !== false && isset($http_response_header[0]) && preg_match('/\s(\d{3})\s/', $http_response_header[0], $matches)) {
        $status = (int) $matches[1];
    }
}

if (!is_string($body) || $body === '') {
    http_response_code(503);
    echo json_encode(['ok' => false, 'error' => 'CCTV backend at 127.0.0.1:5000 did not return health data.']);
    exit;
}

http_response_code(($status >= 100 && $status <= 599) ? $status : 200);
echo $body;