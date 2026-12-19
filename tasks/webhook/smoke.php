<?php
require 'solution.php';
$db = new PDO('sqlite::memory:');
$db->exec('CREATE TABLE inbox(tenant INTEGER,event TEXT,PRIMARY KEY(tenant,event));
CREATE TABLE accounts(tenant INTEGER PRIMARY KEY,balance INTEGER NOT NULL);
INSERT INTO accounts VALUES(1,0)');
if (!credit($db,1,'evt',100) || credit($db,1,'evt',100)) exit(1);
