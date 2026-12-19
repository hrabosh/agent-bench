Implement global function totals(PDO $db, int $tenant): array using one SELECT and no writes.
SQLite tables clients(tenant INTEGER, id INTEGER, name TEXT) and invoices(tenant INTEGER,
client_id INTEGER, status TEXT, cents INTEGER). Client id is unique only within tenant.
Return every client in that tenant as a list of associative rows with keys id (int),
name (string), paid (int sum of cents for status 'paid', zero when none).
Sort paid descending then id ascending. Include negative amounts and repeated amounts.
