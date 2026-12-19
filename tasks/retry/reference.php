<?php
declare(strict_types=1);

function retryDelay(int $status, int $attempt, ?int $retryAfter = null): ?int
{
    if ($attempt < 1) throw new InvalidArgumentException();
    if ($attempt > 5 || (!in_array($status, [408, 429], true) && ($status < 500 || $status > 599))) {
        return null;
    }
    return min(60, max(1 << ($attempt - 1), $retryAfter ?? 0));
}
