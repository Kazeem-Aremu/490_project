# Author: Synthetic student example B
# Assignment: SEL-01 - Campus Workshop Placement
# Purpose: Report the appropriate workshop placement.
# Input: Integer score, followed by integer practice hours.
# Output: One placement line, or Invalid input.
# Note: this version uses or where the rule says and.

score = int(input())
practice_hours = int(input())

if score < 0 or score > 100 or practice_hours < 0 or practice_hours > 40:
    print("Invalid input")
else:
    if score >= 80 or practice_hours >= 10:
        placement = "Advanced"
    elif score >= 60:
        placement = "Standard"
    else:
        placement = "Foundation"

    print(f"Placement: {placement}")
