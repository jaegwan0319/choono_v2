import pandas as pd
import os
import re

def load_members(file_path):
    """
    부원 명단 파일을 로드합니다.
    - .txt: 줄바꿈으로 구분된 이름 목록
    - .csv 또는 .xlsx: 첫 번째 열을 이름 목록으로 가져옴
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"명단 파일을 찾을 수 없습니다: {file_path}")
        
    _, ext = os.path.splitext(file_path.lower())
    
    if ext == '.txt':
        with open(file_path, 'r', encoding='utf-8') as f:
            members = [line.strip() for line in f if line.strip()]
        return members
    elif ext == '.csv':
        df = pd.read_csv(file_path)
        return df.iloc[:, 0].dropna().astype(str).str.strip().tolist()
    elif ext in ['.xlsx', '.xls']:
        df = pd.read_excel(file_path)
        return df.iloc[:, 0].dropna().astype(str).str.strip().tolist()
    else:
        raise ValueError("지원하지 않는 파일 형식입니다. (.txt, .csv, .xlsx, .xls만 지원)")

def load_bank_statement(file_path):
    """
    은행 거래 내역 파일을 pandas DataFrame으로 로드합니다.
    헤더 행이 상단 메타 정보(예: "토스뱅크 거래내역" 타이틀) 밑에 있는 경우 자동으로 실제 헤더를 찾아 설정합니다.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"거래 내역 파일을 찾을 수 없습니다: {file_path}")
        
    _, ext = os.path.splitext(file_path.lower())
    
    df = None
    if ext == '.csv':
        try:
            df = pd.read_csv(file_path, encoding='utf-8', header=None)
        except UnicodeDecodeError:
            df = pd.read_csv(file_path, encoding='euc-kr', header=None)
    elif ext in ['.xlsx', '.xls']:
        try:
            df = pd.read_excel(file_path, header=None)
        except Exception as e:
            # 엑셀 파일 형식이 비표준(HTML 형식 등)인 경우 대응
            try:
                dfs = pd.read_html(file_path)
                if dfs:
                    df = dfs[0]
            except Exception:
                raise e
    elif ext == '.txt':
        # 기존 bill.txt 호환용 (이름 금액 형식)
        data = []
        with open(file_path, 'r', encoding='utf-8') as f:
            for line in f:
                tokens = line.strip().split()
                if len(tokens) >= 2:
                    try:
                        name = " ".join(tokens[:-1])
                        amount = int(tokens[-1].replace(',', ''))
                        data.append({'입금자명': name, '입금금액': amount})
                    except ValueError:
                        continue
        return pd.DataFrame(data)
    else:
        raise ValueError("지원하지 않는 파일 형식입니다. (.csv, .xlsx, .xls, .txt만 지원)")

    if df is not None:
        # 완전히 비어있는 행을 먼저 드롭하여 인덱스 최적화
        df = df.dropna(how='all').reset_index(drop=True)
        
        # 디버그용 콘솔 출력: 파일 로드 직후 원본 상위 10개 행 출력
        print("\n=== [디버그] 거래 내역 로드 완료 (원본 데이터 상위 10행) ===")
        print(df.head(10).to_string())
        print("=========================================================\n")
        
        # 실제 데이터 헤더 행 찾기 (헤더에 흔히 들어가는 키워드들)
        header_keywords = ['일시', '일자', '날짜', '시간', '구분', '적요', '내용', '입금', '출금', '잔액', '거래', '보낸', '받은', '수납', '지출', '이름', '예금주']
        best_row_idx = 0
        max_matches = 0
        
        # 첫 15줄을 스캔하여 헤더 후보를 찾음
        for i in range(min(len(df), 15)):
            row_vals = df.iloc[i].fillna('').astype(str).tolist()
            
            # 데이터 행(날짜나 순수 숫자가 가득한 행)이 헤더로 오인되는 것을 방지
            # 행 내에 날짜 포맷이 있거나 숫자로만 채워진 셀의 비율이 높으면 헤더 후보에서 감점 또는 제외
            num_numeric_or_date = 0
            for val in row_vals:
                val_clean = val.replace(' ', '')
                # 숫자이거나 날짜/시간 포맷(예: 2026-06-27, 23:17:00, 2026.06.27)인지 대략 판별
                if val_clean.isdigit() or re.search(r'\d{2,4}[-./]\d{1,2}[-./]\d{1,2}', val_clean) or re.search(r'\d{1,2}:\d{2}', val_clean):
                    num_numeric_or_date += 1
            
            # 숫자가 너무 많은 데이터 행은 패스
            if len(row_vals) > 0 and (num_numeric_or_date / len(row_vals)) > 0.5:
                continue
                
            matches = sum(1 for val in row_vals if any(kw in val.replace(' ', '').lower() for kw in header_keywords))
            if matches > max_matches:
                max_matches = matches
                best_row_idx = i
                
        # 매칭된 키워드가 1개 이상인 행이 발견되면 해당 행을 진짜 헤더로 사용
        if max_matches >= 1:
            print(f"[디버그] 감지된 헤더 행 인덱스: {best_row_idx} (키워드 매칭 수: {max_matches})")
            new_columns = df.iloc[best_row_idx].fillna('').astype(str).str.strip().tolist()
            # 빈 컬럼명 또는 nan 처리
            for idx, col in enumerate(new_columns):
                if not col or col.lower() == 'nan':
                    new_columns[idx] = f"Unnamed_{idx}"
            df.columns = new_columns
            df = df.iloc[best_row_idx + 1:].reset_index(drop=True)
        else:
            print("[디버그] 헤더 행 감지 실패. 첫 번째 행을 헤더로 지정합니다.")
            # 발견하지 못하면 첫 번째 행을 컬럼으로 지정
            new_columns = df.iloc[0].fillna('').astype(str).str.strip().tolist()
            for idx, col in enumerate(new_columns):
                if not col or col.lower() == 'nan':
                    new_columns[idx] = f"Unnamed_{idx}"
            df.columns = new_columns
            df = df.iloc[1:].reset_index(drop=True)
            
        # 컬럼 이름의 공백 및 문자열 정리
        df.columns = [str(c).strip() for c in df.columns]
        # 완전히 비어있는 데이터 행 다시 정리
        df = df.dropna(how='all')
        
    return df

def find_likely_columns(df):
    """
    DataFrame 내에서 '입금자명(이름)'과 '입금금액'으로 추정되는 컬럼의 이름을 찾아 반환합니다.
    """
    name_col = None
    amount_col = None
    
    candidate_cols = list(df.columns)
    
    name_keywords = ['입금자', '보낸분', '보내신분', '내용', '적요', '거래자', '이름', '고객명']
    amount_keywords = ['입금액', '입금금액', '거래금액', '금액', '받은금액']
    
    for col in candidate_cols:
        col_str = str(col).replace(' ', '').lower()
        if any(kw in col_str for kw in name_keywords) and not name_col:
            name_col = col
        if any(kw in col_str for kw in amount_keywords) and not amount_col:
            amount_col = col
            
    if not name_col or not amount_col:
        for i in range(min(len(df), 5)):
            row_values = df.iloc[i].astype(str).tolist()
            for idx, val in enumerate(row_values):
                val_clean = val.replace(' ', '').lower()
                if not name_col and any(kw in val_clean for kw in name_keywords):
                    name_col = df.columns[idx]
                if not amount_col and any(kw in val_clean for kw in amount_keywords):
                    amount_col = df.columns[idx]
                    
    if not name_col and len(candidate_cols) > 0:
        name_col = candidate_cols[0]
    if not amount_col and len(candidate_cols) > 1:
        amount_col = candidate_cols[1]
        
    return name_col, amount_col
