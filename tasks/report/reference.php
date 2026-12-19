<?php
declare(strict_types=1);

function totals(PDO $db, int $tenant): array
{
    $q = $db->prepare("SELECT c.id, c.name, COALESCE(SUM(i.cents),0) AS paid
        FROM clients c LEFT JOIN invoices i
        ON i.tenant=c.tenant AND i.client_id=c.id AND i.status='paid'
        WHERE c.tenant=? GROUP BY c.id,c.name ORDER BY paid DESC,c.id ASC");
    $q->execute([$tenant]);
    return $q->fetchAll(PDO::FETCH_ASSOC);
}
