Implement global final readonly class Event. Constructor takes public properties in order:
string $id, string $type, DateTimeImmutable $at, array $payload.
Throw InvalidArgumentException for either string blank after PHP trim().
Preserve all original values including whitespace on nonblank strings.
