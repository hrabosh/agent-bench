<?php
foreach ([200,400,409,499,600] as $s) check(retryDelay($s,1,55) === null);
foreach ([408,429,500,503,599] as $s) {
    foreach ([1,2,4,8,16,null] as $i=>$value) check(retryDelay($s,$i+1) === $value);
    check(retryDelay($s,3,-1) === 4 && retryDelay($s,3,7) === 7);
    check(retryDelay($s,5,PHP_INT_MAX) === 60 && retryDelay($s,PHP_INT_MAX) === null);
}
foreach ([0,-1] as $a) raises(InvalidArgumentException::class,fn()=>retryDelay(200,$a));
