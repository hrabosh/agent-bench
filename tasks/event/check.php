<?php
$at = new DateTimeImmutable();
$e = new Event(' 0 ', '0', $at, ['a'=>[2]]);
$r = new ReflectionClass($e);
check($r->isFinal() && $r->isReadOnly());
check($e->id === ' 0 ' && $e->type === '0' && $e->at === $at && $e->payload === ['a'=>[2]]);
foreach (['id'=>'string','type'=>'string','at'=>'DateTimeImmutable','payload'=>'array'] as $k=>$t) {
    check((string)$r->getProperty($k)->getType() === $t);
}
foreach ([['', 'a'], [" \t", 'a'], ['b', "\n"], ['b','']] as [$id,$type]) {
    raises(InvalidArgumentException::class, fn()=>new Event($id,$type,$at,[]));
}
