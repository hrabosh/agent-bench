<?php
declare(strict_types=1);

function cents(string $amount): int
{
    if (!preg_match('/\A([0-9]+)(?:\.([0-9]{1,2}))?\z/', $amount, $m)) {
        throw new InvalidArgumentException();
    }
    $digits = ltrim($m[1] . str_pad($m[2] ?? '', 2, '0'), '0');
    $max = (string) PHP_INT_MAX;
    if (strlen($digits) > strlen($max)
        || (strlen($digits) === strlen($max) && strcmp($digits, $max) > 0)) {
        throw new OverflowException();
    }
    return (int) $digits;
}
