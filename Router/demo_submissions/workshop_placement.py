# Author: Synthetic student example A
# Course: Introductory programming / capstone test fixture
# Assignment: SEL-01 - Campus Workshop Placement
# Version: 1.0
# Purpose: Report the appropriate workshop placement.
# Input: Integer score, followed by integer practice hours.
# Process: Check allowed ranges, then use nested decisions.
# Output: One placement line, or Invalid input.
# Assumption: Two integer input lines are supplied.

assessment_score = int(input())
hours = int(input())

if 0 <= assessment_score <= 100 and 0 <= hours <= 40:
    if assessment_score < 60:
        level = "Foundation"
    elif assessment_score >= 80:
        if hours >= 10:
            level = "Advanced"
        else:
            level = "Standard"
    else:
        level = "Standard"

    print(f"Placement: {level}")
else:
    print("Invalid input")
