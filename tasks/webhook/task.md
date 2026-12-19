Implement global function credit(PDO $db, int $tenant, string $event, int $cents): bool.
Input is already authenticated. SQLite with exceptions enabled, no transaction at entry.
Tables: inbox(tenant INTEGER, event TEXT, PRIMARY KEY(tenant,event)),
accounts(tenant INTEGER PRIMARY KEY, balance INTEGER NOT NULL).
Atomically claim (tenant,event) BEFORE updating the balance. Credit positive cents once.
Return true on first success and false on duplicate even if amount differs. Concurrent deliveries
on separate connections must not double credit or throw on duplicates. SQLite busy timeout is set.
Validate nonpositive cents first (InvalidArgumentException). Missing account on first delivery
throws DomainException. Roll back claim and balance together on any failure, propagate database
errors, leave no open transaction. Do not change schema or connection settings.
