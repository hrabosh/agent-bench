<?php
require 'solution.php';
$event = new Event('1', 'paid', new DateTimeImmutable(), []);
if ($event->id !== '1') exit(1);
