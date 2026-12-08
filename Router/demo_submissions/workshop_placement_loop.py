# Author: Synthetic student example D
# Assignment: SEL-01 - Campus Workshop Placement
# Note: the while loop never changes the value it is testing.

score = int(input())
practice_hours = int(input())

checked = 0
while checked < 1:
    if score >= 80 and practice_hours >= 10:
        placement = "Advanced"
    elif score >= 60:
        placement = "Standard"
    else:
        placement = "Foundation"

print(f"Placement: {placement}")
