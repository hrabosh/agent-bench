<?php
declare(strict_types=1);

function check(bool $ok): void
{
    if (!$ok) throw new RuntimeException('Assertion failed at line '.debug_backtrace()[0]['line']);
}

function raises(string $class, callable $call): void
{
    try {
        $call();
    } catch (Throwable $e) {
        if ($e instanceof $class) return;
        throw $e;
    }
    throw new RuntimeException("Expected $class");
}

check((bool)preg_match('/^\s*<\?php\s+declare\s*\(\s*strict_types\s*=\s*1\s*\)\s*;/',file_get_contents('solution.php')));
require 'solution.php';
require 'check.php';
echo "BENCH_OK\n";
