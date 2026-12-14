"""
Lecture 3 code examples: recursion.

A recursive function calls itself on a smaller version of the same problem.
Every recursive function needs:
  1. a BASE CASE   - a simple input answered directly, which stops the recursion
  2. a RECURSIVE CASE - reduces the problem and calls the function again

Each call is pushed onto the CALL STACK. Python limits the depth
(sys.getrecursionlimit(), usually 1000); going deeper raises RecursionError.
"""


def factorial(n: int) -> int:
    """n! = n * (n-1)!   Base case: 0! = 1.   Time: O(n), call-stack depth: O(n)."""
    if n == 0:                      # base case
        return 1
    return n * factorial(n - 1)     # recursive case


def fibonacci_naive(n: int) -> int:
    """Naive Fibonacci: two recursive calls per step -> exponential time O(2^n).
    The same sub-problems are computed again and again."""
    if n < 2:
        return n
    return fibonacci_naive(n - 1) + fibonacci_naive(n - 2)


def fibonacci_memo(n: int, memo: dict | None = None) -> int:
    """MEMOIZATION: store results that were already computed -> O(n) time."""
    if memo is None:
        memo = {}
    if n < 2:
        return n
    if n not in memo:
        memo[n] = fibonacci_memo(n - 1, memo) + fibonacci_memo(n - 2, memo)
    return memo[n]


def binary_search(items: list, target, low: int = 0, high: int | None = None) -> int:
    """Recursive binary search on a SORTED list. Returns the index or -1.
    Each call halves the range -> O(log n)."""
    if high is None:
        high = len(items) - 1
    if low > high:                  # base case: empty range, not found
        return -1
    mid = (low + high) // 2
    if items[mid] == target:
        return mid
    if items[mid] < target:
        return binary_search(items, target, mid + 1, high)
    return binary_search(items, target, low, mid - 1)


def sum_digits(n: int) -> int:
    """Sum of the digits of a non-negative integer: sum_digits(123) == 6."""
    if n < 10:
        return n
    return n % 10 + sum_digits(n // 10)


if __name__ == "__main__":
    print(factorial(5))                       # 120
    print(fibonacci_memo(40))                 # fast, thanks to memoization
    print(binary_search([1, 3, 5, 7, 9], 7))  # 3
    print(sum_digits(2024))                   # 8
