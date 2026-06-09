import json

with open('data/test.json', 'r', encoding='utf-8') as f:
    tests = json.load(f)

with open('artifacts/traces/summary.json', 'r', encoding='utf-8') as f:
    results = json.load(f)

passed = 0
total = len(tests)

print("Kết quả đánh giá chi tiết:")
print("-" * 50)

for i in range(total):
    test = tests[i]
    result = results[i]
    
    expected_status = test.get('expected_status')
    expected_route = test.get('expected_route', [])
    
    actual = result.get('actual_route', {})
    actual_status = actual.get('status')
    
    needs_policy_expected = "policy" in expected_route
    needs_data_expected = "data" in expected_route
    
    route_match = (needs_policy_expected == actual.get("needs_policy")) and \
                  (needs_data_expected == actual.get("needs_data"))
                  
    status_match = expected_status == actual_status
    
    if status_match and route_match:
        passed += 1
    else:
        print(f"❌ Q{i+1}: {test['question']}")
        print(f"   Expected: status={expected_status}, route={expected_route}")
        print(f"   Actual  : status={actual_status}, policy={actual.get('needs_policy')}, data={actual.get('needs_data')}")

print("-" * 50)
print(f"✅ TỔNG KẾT: PASS {passed}/{total} ({passed/total*100:.1f}%)")
