Fix the global function retryDelay(int $status, int $attempt, ?int $retryAfter = null): ?int.
Validate attempt first. Values below 1 throw InvalidArgumentException.
Retry only 408, 429 and 500..599, otherwise return null. Stop after attempt 5.
For retryable attempts return seconds, the larger of 2^(attempt-1) and nonnegative Retry-After,
capped at 60. Ignore negative hints. Handle PHP_INT_MAX safely.
