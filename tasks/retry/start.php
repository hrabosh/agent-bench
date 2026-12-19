<?php
declare(strict_types=1);

function retryDelay(int $status, int $attempt, ?int $retryAfter = null): ?int
{
    return $status >= 500 ? 2 ** $attempt : null;
}
