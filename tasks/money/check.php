<?php
foreach ([['0',0],['007.1',710],['0.01',1],['19.99',1999],['999',99900],
          ['92233720368547758.07',PHP_INT_MAX],[str_repeat('0',80).'1',100]] as [$s,$n]) {
    check(cents($s) === $n);
}
foreach (['','+1','-0.01',' 2','2.',"2\n",'2,3','3.001','1e2','.1'] as $s) {
    raises(InvalidArgumentException::class,fn()=>cents($s));
}
foreach (['92233720368547758.08',str_repeat('9',80)] as $s) {
    raises(OverflowException::class,fn()=>cents($s));
}
