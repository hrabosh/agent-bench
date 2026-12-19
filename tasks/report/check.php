<?php
class CountingPDO extends PDO {
    public int $calls = 0;
    public function prepare(string $query, array $options=[]): PDOStatement|false {
        ++$this->calls;
        return parent::prepare($query,$options);
    }
    public function query(string $query, ?int $fetchMode=null, mixed ...$args): PDOStatement|false {
        ++$this->calls;
        return parent::query($query,$fetchMode,...$args);
    }
}
$db = new CountingPDO('sqlite::memory:');
$db->exec("CREATE TABLE clients(tenant INTEGER,id INTEGER,name TEXT);
CREATE TABLE invoices(tenant INTEGER,client_id INTEGER,status TEXT,cents INTEGER);
INSERT INTO clients VALUES(2,1,'Z'),(1,5,'B'),(1,3,'C'),(1,1,'B'),(1,2,'D');
INSERT INTO invoices VALUES(2,1,'paid',900),(1,5,'paid',30),(1,5,'paid',30),
(1,1,'paid',-10),(1,2,'open',500),(1,6,'paid',9);
PRAGMA query_only=ON");
$row = fn($id,$name,$paid)=>compact('id','name','paid');
check(totals($db,1) === [$row(5,'B',60),$row(2,'D',0),$row(3,'C',0),$row(1,'B',-10)]);
check($db->calls === 1);
check(totals($db,2) === [$row(1,'Z',900)] && totals($db,3) === []);
