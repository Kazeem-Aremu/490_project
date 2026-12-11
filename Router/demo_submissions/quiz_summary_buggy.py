# Author: Synthetic student example D
# Assignment: REP-02 - Quiz Score Summary
# Purpose: Produce counts and an average for valid quiz scores.
# Input: One integer per line; -1 terminates the sequence.
# Output: Invalid messages, counts, and an average.
# Note: this version uses > 60 for passing and divides without checking.

total = 0
valid = 0
passed = 0
failed = 0

while True:
    mark = int(input())
    if mark == -1:
        break
    if mark < 0 or mark > 100:
        print("Invalid score")
    else:
        total = total + mark
        valid = valid + 1
        if mark > 60:
            passed = passed + 1
        else:
            failed = failed + 1

print(f"Valid scores: {valid}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
print(f"Average: {total / valid:.2f}")
