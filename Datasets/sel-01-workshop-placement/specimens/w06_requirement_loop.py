# Author: Synthetic student example B
# Course: Introductory programming / capstone test fixture
# Assignment: SEL-01 - Campus Workshop Placement
# Version: 1.0
# Purpose: Report the appropriate workshop placement.
# Input: Integer score, followed by integer practice hours.
# Process: Validate input and select one placement.
# Output: One placement line, or Invalid input.
# Assumption: Two integer input lines are supplied.
 
inputs = []
while len(inputs) < 2:
    inputs.append(int(input()))
score = inputs[0]
practice_hours = inputs[1]
 
if (score < 0 or score > 100 or
        practice_hours < 0 or practice_hours > 40):
    print("Invalid input")
else:
    if score >= 80 and practice_hours >= 10:
        placement = "Advanced"
    elif score >= 60:
        placement = "Standard"
    else:
        placement = "Foundation"
 
    print(f"Placement: {placement}")
