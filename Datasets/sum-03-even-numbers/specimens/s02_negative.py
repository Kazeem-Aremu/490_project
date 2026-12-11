# Author: Synthetic student example F
# Course: Introductory programming / capstone test fixture
# Assignment: SUM-03 - Sum of Even Numbers
# Version: 1.0
# Purpose: Add up the even numbers in a sequence ending with 0.
# Input: One integer per line; 0 ends the sequence and is not data.
# Process: Keep a running sum and count of the even numbers.
# Output: The even sum and count, or No even numbers.

even_sum = 0
even_count = 0

number = int(input())
while number != 0:
    # even means no remainder when divided by 2 (true for negatives too)
    if number > 0 and number % 2 == 0:
        even_sum += number
        even_count += 1
    number = int(input())

if even_count == 0:
    print("No even numbers")
else:
    print(f"Even sum: {even_sum}")
    print(f"Even count: {even_count}")
