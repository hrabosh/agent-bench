Implement global function cents(string $amount): int. Convert an unsigned decimal amount to cents.
Accept one or more ASCII digits including leading zeros and optionally a dot followed by one or two digits.
Reject all other forms with InvalidArgumentException. Use exact integer/string arithmetic, no floats.
Throw OverflowException above PHP_INT_MAX cents. Assume 64-bit PHP.
