<?php
declare(strict_types=1);

function credit(PDO $db, int $tenant, string $event, int $cents): bool
{
    if ($cents <= 0) throw new InvalidArgumentException();
    $db->beginTransaction();
    try {
        $claim = $db->prepare('INSERT INTO inbox(tenant,event) VALUES(?,?)
            ON CONFLICT(tenant,event) DO NOTHING');
        $claim->execute([$tenant, $event]);
        $fresh = $claim->rowCount() === 1;
        if ($fresh) {
            $update = $db->prepare('UPDATE accounts SET balance=balance+? WHERE tenant=?');
            $update->execute([$cents, $tenant]);
            if ($update->rowCount() !== 1) throw new DomainException();
        }
        $db->commit();
        return $fresh;
    } catch (Throwable $e) {
        if ($db->inTransaction()) $db->rollBack();
        throw $e;
    }
}
