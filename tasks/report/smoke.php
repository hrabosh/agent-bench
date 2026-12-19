<?php
require 'solution.php';
$db = new PDO('sqlite::memory:');
$db->exec("CREATE TABLE clients(tenant INTEGER,id INTEGER,name TEXT);
CREATE TABLE invoices(tenant INTEGER,client_id INTEGER,status TEXT,cents INTEGER);
INSERT INTO clients VALUES(1,1,'A')");
if (totals($db,1) !== [['id'=>1,'name'=>'A','paid'=>0]]) exit(1);
