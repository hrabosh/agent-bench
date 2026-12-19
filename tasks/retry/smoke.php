<?php
require 'solution.php';
if (retryDelay(429, 1) !== 1) exit(1);
