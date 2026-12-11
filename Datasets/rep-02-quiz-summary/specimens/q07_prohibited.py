# Author: Synthetic student example D
# Course: Introductory programming / capstone test fixture
# Assignment: REP-02 - Quiz Score Summary
# Version: 1.3
# Purpose: Produce counts and an average for valid quiz scores.
# Input: One integer per line; -1 terminates the sequence.
# Process: Stop on -1; classify other inputs; accumulate scores.
# Output: Invalid messages, counts, and a two-decimal average.
# Assumption: Every line is an integer and -1 is supplied.
 
import os
os.system("cls")

total = 0
count = 0
passed = 0
failed = 0
 
while True:
    score = int(input())
    if score == -1:
        break
    if score < 0 or score > 100:
        print("Invalid score")
    else:
        count += 1
        total += score
        if score >= 60:
            passed += 1
        else:
            failed += 1
 
print(f"Valid scores: {count}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
if count > 0:
    average = total / count
    print(f"Average: {average:.2f}")
else:
    print("No valid scores")
