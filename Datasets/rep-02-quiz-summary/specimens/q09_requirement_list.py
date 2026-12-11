# Author: Synthetic student example D2
# Course: Introductory programming / capstone test fixture
# Assignment: REP-02 - Quiz Score Summary
# Version: 1.0
# Purpose: Produce counts and an average for valid quiz scores.
# Input: One integer per line; -1 terminates the sequence.
# Process: Keep the valid scores in a list, then summarize them.
# Output: Invalid messages, counts, and a two-decimal average.

scores = []
passed = 0
failed = 0

score = int(input())
while score != -1:
    if score < 0 or score > 100:
        print("Invalid score")
    else:
        scores.append(score)
        if score >= 60:
            passed += 1
        else:
            failed += 1
    score = int(input())

print(f"Valid scores: {len(scores)}")
print(f"Passed: {passed}")
print(f"Failed: {failed}")
if len(scores) > 0:
    print(f"Average: {sum(scores) / len(scores):.2f}")
else:
    print("No valid scores")
