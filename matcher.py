import re
import pandas as pd

def clean_name(name_str):
    """
    입금자명에서 학번, 기수, 괄호 등 불필요한 접미사를 제거하고 순수 이름만 추출합니다.
    예:
    - "홍길동21" -> "홍길동"
    - "이영희(MT)" -> "이영희"
    - "김철수회비" -> "김철수"
    - "박재관 20" -> "박재관"
    """
    if not isinstance(name_str, str):
        name_str = str(name_str)
    
    name = name_str.strip()
    
    # 1. 괄호와 괄호 안의 내용 제거 (예: "홍길동(회비)" -> "홍길동")
    name = re.sub(r'\(.*?\)', '', name)
    name = re.sub(r'\[.*?\]', '', name)
    
    # 2. 이름 끝에 붙은 숫자 제거 (예: "홍길동21", "홍길동 20" -> "홍길동")
    name = re.sub(r'\d+', '', name)
    
    # 3. 흔히 쓰이는 회비/행사 관련 키워드 제거 (예: "홍길동회비", "홍길동mt", "홍길동스터디")
    keywords = ['회비', 'mt', 'MT', '보증금', '스터디', '참가비', '참가', '동아리']
    for kw in keywords:
        # 이름 뒤에 붙어있을 때만 제거
        if name.endswith(kw):
            name = name[:-len(kw)]
            
    return name.strip()

def match_deposits(members, df_statement, due_amount, name_col, amount_col):
    """
    부원 명단과 거래 내역을 대조합니다.
    동명이인은 합산하여 처리하지 않고, 각각 독립된 납부 대상(행)으로 분리하여 
    입금 내역을 순차적으로 할당 매칭합니다.
    """
    # members 리스트의 각 원소를 독립된 고유 부원(딕셔너리)으로 관리
    member_list = []
    for idx, name in enumerate(members):
        member_list.append({
            'id': idx,
            'name': name,
            'required_amount': due_amount,
            'paid_amount': 0
        })
        
    unidentified_deposits = []  # 미확인 입금 내역 목록
    matched_records = []        # 매칭 성공한 거래 내역 기록
    
    for idx, row in df_statement.iterrows():
        raw_name = row[name_col]
        if pd.isna(raw_name) or str(raw_name).strip() == '':
            continue
            
        raw_name = str(raw_name).strip()
        cleaned = clean_name(raw_name)
        
        try:
            amount = int(str(row[amount_col]).replace(',', '').replace('원', '').strip())
        except (ValueError, TypeError):
            amount = 0
            
        if amount <= 0:
            continue
            
        # cleaned 이름과 매칭되는 부원 검색
        # 1순위: 이름이 일치하면서 아직 목표 회비를 완납하지 못한 부원을 순차 검색
        matched_member = None
        for m in member_list:
            if m['name'] == cleaned and m['paid_amount'] < m['required_amount']:
                matched_member = m
                break
                
        # 2순위: 모두 완납된 상태라면, 이름이 일치하는 첫 번째 부원에게 가산(초과 입금 처리)
        if not matched_member:
            for m in member_list:
                if m['name'] == cleaned:
                    matched_member = m
                    break
                    
        if matched_member:
            matched_member['paid_amount'] += amount
            matched_records.append({
                'index': idx,
                'raw_name': raw_name,
                'cleaned_name': cleaned,
                'amount': amount,
                'member_id': matched_member['id']
            })
        else:
            # 명단에 일치하는 이름이 아예 없음
            unidentified_deposits.append({
                'index': idx,
                'raw_name': raw_name,
                'cleaned_name': cleaned,
                'amount': amount,
                'status': '일치하는 부원 없음'
            })
            
    # 결과 분류
    paid_members = []       # 완납자
    unpaid_members = []     # 미납자
    overpaid_members = []   # 초과 납부자
    
    for m in member_list:
        paid_sum = m['paid_amount']
        target_amount = m['required_amount']
        
        if paid_sum >= target_amount:
            if paid_sum > target_amount:
                overpaid_members.append({
                    'name': m['name'],
                    'required_amount': target_amount,
                    'paid_amount': paid_sum,
                    'over_amount': paid_sum - target_amount,
                    'required_count': 1
                })
            else:
                paid_members.append({
                    'name': m['name'],
                    'required_amount': target_amount,
                    'paid_amount': paid_sum,
                    'required_count': 1
                })
        else:
            unpaid_amount = target_amount - paid_sum
            unpaid_members.append({
                'name': m['name'],
                'required_amount': target_amount,
                'paid_amount': paid_sum,
                'unpaid_amount': unpaid_amount,
                'unpaid_count': 1,
                'required_count': 1
            })
            
    return {
        'paid': paid_members,
        'unpaid': unpaid_members,
        'overpaid': overpaid_members,
        'unidentified': unidentified_deposits,
        'matched_records': matched_records
    }

def generate_notice_text(unpaid_members, due_amount):
    """
    미납자 목록을 기반으로 단톡방 공지용 텍스트를 생성합니다.
    """
    if not unpaid_members:
        return "🎉 모든 부원이 회비를 납부하였습니다! 완납 상태입니다."
        
    text = "📢 [회비 미납자 안내]\n"
    text += "아래 부원들께서는 회비 입금을 부탁드립니다. (기준 금액: {:,}원)\n\n".format(due_amount)
    
    for m in sorted(unpaid_members, key=lambda x: x['name']):
        # 미납 횟수 또는 미납 금액을 표시
        if m['required_count'] > 1:
            text += "- {}님: {:,}원 미납 (총 {}회 중 {}회 미납)\n".format(
                m['name'], m['unpaid_amount'], m['required_count'], m['unpaid_count']
            )
        else:
            text += "- {}님: {:,}원 미납\n".format(m['name'], m['unpaid_amount'])
            
    text += "\n※ 입금 시 본인 실명으로 입금해 주시기 바랍니다.\n"
    text += "※ 타인 명의로 입금하신 경우 총무에게 꼭 말씀해 주세요!"
    return text
