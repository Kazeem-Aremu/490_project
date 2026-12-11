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
