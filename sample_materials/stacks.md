# Lecture 1: Stacks

A **stack** is a linear data structure that follows the **LIFO** principle:
*Last In, First Out*. The last element added is the first one removed.

## Core operations
| Operation | Meaning | Time complexity |
|-----------|---------|-----------------|
| `push(x)` | add `x` to the top | O(1) |
| `pop()`   | remove and return the top element | O(1) |
| `peek()`  | return the top element without removing it | O(1) |
| `is_empty()` | check whether the stack is empty | O(1) |

Calling `pop()` on an empty stack is an error called **stack underflow**.
A fixed-size stack that receives too many elements causes **stack overflow**.

## Stacks in Python
Python has no dedicated stack class; a `list` works well:

```python
stack = []
stack.append(1)   # push
stack.append(2)
top = stack.pop() # pop -> 2
```

`append` and `pop` at the end of a list are O(1) (amortized).

## Typical uses
- **Undo** in text editors: each action is pushed; undo pops the last one.
- **Balanced parentheses** checking: push every opening bracket, pop on every
  closing bracket and check that they match.
- **The call stack**: every function call pushes a *frame* with its local
  variables; returning pops it. Deep recursion can overflow the call stack.
- Evaluating expressions in **postfix notation** (e.g. `3 4 + 2 *`).
