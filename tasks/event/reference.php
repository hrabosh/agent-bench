<?php
declare(strict_types=1);

final readonly class Event
{
    public function __construct(
        public string $id,
        public string $type,
        public DateTimeImmutable $at,
        public array $payload,
    ) {
        if (trim($id) === '' || trim($type) === '') {
            throw new InvalidArgumentException();
        }
    }
}
