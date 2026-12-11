# Author: Synthetic student example C
# Course: Introductory programming / capstone test fixture
# Assignment: REP-02 - Quiz Score Summary
# Version: 1.0
# Purpose: Produce counts and an average for valid quiz scores.
# Input: One integer per line; -1 terminates the sequence.
# Process: Stop on -1; classify other inputs; accumulate scores.
# Output: Invalid messages, counts, and a two-decimal average.
# Assumption: Every line is an integer and -1 is supplied.

score_sum = 0
number_valid = 0
number_passed = 0
number_failed = 0

while True:
    mark = int(input())
    if mark == -1:
        break
    if mark < 0 or mark > 100:
        print("Invalid score")
    else:
        score_sum = score_sum + mark
        number_valid = number_valid + 1
        if mark < 60:
            number_failed = number_failed + 1
        else:
            number_passed = number_passed + 1

print(f"Valid scores: {number_valid}")
print(f"Passed: {number_passed}")
print(f"Failed: {number_failed}")
if number_valid > 0:
    mean = score_sum / number_valid
    print(f"Average: {mean:.2f}")
else:
    print("No valid scores")
