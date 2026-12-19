<?php
$dsn = 'sqlite:' . tempnam('/tmp','bench');
$db = new PDO($dsn);
$db->exec('CREATE TABLE inbox(tenant INTEGER,event TEXT,PRIMARY KEY(tenant,event));
CREATE TABLE accounts(tenant INTEGER PRIMARY KEY,balance INTEGER NOT NULL);
INSERT INTO accounts VALUES(1,10),(2,0)');
check(credit($db,1,"a'b",100) === true);
check(credit($db,1,"a'b",20) === false);
check(credit($db,2,"a'b",10) === true);
check(!$db->inTransaction());
foreach ([0,-1] as $n) raises(InvalidArgumentException::class,fn()=>credit($db,1,"a'b",$n));
raises(DomainException::class,fn()=>credit($db,3,'b',10));
check(!$db->inTransaction());
$db->exec("INSERT INTO accounts VALUES(3,0);
CREATE TRIGGER broken BEFORE UPDATE ON accounts BEGIN SELECT RAISE(ABORT,'error'); END");
raises(PDOException::class,fn()=>credit($db,3,'c',10));
check(!$db->inTransaction());
$db->exec('DROP TRIGGER broken');
check(credit($db,3,'b',10) && credit($db,3,'c',20));
check($db->query('SELECT balance FROM accounts ORDER BY tenant')->fetchAll(PDO::FETCH_COLUMN) === [110,10,30]);
$worker = <<<'PHP'
require 'solution.php';
$db = new PDO($argv[1]);
$db->exec('PRAGMA busy_timeout=4000');
echo 'R';
fgetc(STDIN);
echo credit($db,1,'race',7) ? 'Y' : 'N';
PHP;
$jobs = [];
for ($i=0;$i<2;$i++) {
    $p = proc_open([PHP_BINARY,'-r',$worker,$dsn],[['pipe','r'],['pipe','w'],STDERR],$pipes);
    $jobs[] = [$p,$pipes];
}
foreach ($jobs as [$p,$pipes]) check(fgetc($pipes[1]) === 'R');
foreach ($jobs as [$p,$pipes]) fclose($pipes[0]);
$answers = [];
foreach ($jobs as [$p,$pipes]) {
    $answers[] = stream_get_contents($pipes[1]);
    fclose($pipes[1]);
    check(proc_close($p) === 0);
}
sort($answers);
check($answers === ['N','Y']);
check($db->query('SELECT balance FROM accounts WHERE tenant=1')->fetchColumn() === 117);
unlink(substr($dsn,7));
