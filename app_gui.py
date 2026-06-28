import sys
import os
import re
import pandas as pd
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QLineEdit, QPushButton, QFileDialog, QTabWidget, QTableWidget, 
    QTableWidgetItem, QHeaderView, QMessageBox, QComboBox, 
    QGroupBox, QFormLayout, QApplication, QTextEdit
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDropEvent

# 모듈 상대 경로 임포트 에러 방지
try:
    from data_io import load_members, load_bank_statement, find_likely_columns
    from matcher import match_deposits, generate_notice_text
except ImportError:
    from choono_v2.data_io import load_members, load_bank_statement, find_likely_columns
    from choono_v2.matcher import match_deposits, generate_notice_text

class NumericTableWidgetItem(QTableWidgetItem):
    """
    원화(원)나 횟수(회) 등의 단위가 섞인 문자열을 올바르게 숫자로 정렬할 수 있도록 비교 연산을 오버라이드한 아이템입니다.
    """
    def __lt__(self, other):
        if isinstance(other, QTableWidgetItem):
            try:
                # 숫자, 소수점, 마이너스 부호 외의 모든 문자를 지우고 비교
                self_val = float(re.sub(r'[^\d.-]', '', self.text()))
                other_val = float(re.sub(r'[^\d.-]', '', other.text()))
                return self_val < other_val
            except ValueError:
                pass
        return super().__lt__(other)

class DragDropWidget(QGroupBox):
    """
    드래그 앤 드롭을 지원하는 파일 업로드 영역입니다.
    """
    file_dropped = pyqtSignal(str)
    
    def __init__(self, title, placeholder_text, parent=None):
        super().__init__(title, parent)
        self.file_path = ""
        self.setAcceptDrops(True)
        
        self.layout = QVBoxLayout(self)
        self.label = QLabel(placeholder_text)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("color: #7f8c8d; font-size: 11px;")
        
        self.btn_browse = QPushButton("파일 찾기")
        self.btn_browse.setStyleSheet("""
            QPushButton {
                background-color: #34495e;
                color: white;
                border-radius: 4px;
                padding: 5px 10px;
            }
            QPushButton:hover {
                background-color: #2c3e50;
            }
        """)
        
        self.layout.addWidget(self.label)
        self.layout.addWidget(self.btn_browse)
        
        self.setStyleSheet("""
            QGroupBox {
                border: 2px dashed #bdc3c7;
                border-radius: 6px;
                margin-top: 10px;
                background-color: #f8f9fa;
            }
            QGroupBox:title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 3px;
                color: #2c3e50;
                font-weight: bold;
            }
        """)
        
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(self.styleSheet() + "\nQGroupBox { border: 2px dashed #3498db; background-color: #ebf5fb; }")

    def dragLeaveEvent(self, event):
        self.setStyleSheet(self.styleSheet().replace("\nQGroupBox { border: 2px dashed #3498db; background-color: #ebf5fb; }", ""))

    def dropEvent(self, event: QDropEvent):
        self.setStyleSheet(self.styleSheet().replace("\nQGroupBox { border: 2px dashed #3498db; background-color: #ebf5fb; }", ""))
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            self.set_file(file_path)
            self.file_dropped.emit(file_path)
            event.acceptProposedAction()

    def set_file(self, file_path):
        self.file_path = file_path
        file_name = os.path.basename(file_path)
        self.label.setText(f"선택된 파일:\n{file_name}")
        self.label.setStyleSheet("color: #27ae60; font-weight: bold; font-size: 11px;")


class ChoonoApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("광섭이 바보")
        
        # 앱 창 아이콘 설정
        import sys
        from PyQt6.QtGui import QIcon
        if getattr(sys, 'frozen', False):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base_path, "app_icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
            
        self.resize(900, 700)
        
        # 내부 데이터 상태
        self.members = []
        self.df_statement = None
        self.match_results = None
        
        self.init_ui()
        self.apply_theme()
        
    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        
        # 1. 입력 영역 (상단)
        files_layout = QHBoxLayout()
        
        # 왼쪽: 부원 명단 직접 입력 (QTextEdit)
        member_group = QGroupBox("1. 부원 명단 복사/붙여넣기")
        member_layout = QVBoxLayout(member_group)
        self.txt_members = QTextEdit()
        self.txt_members.setPlaceholderText("여기에 부원 이름을 한 줄에 한 명씩 복사해서 붙여넣으세요.\n예시:\n홍길동\n이영희\n김철수")
        member_layout.addWidget(self.txt_members)
        
        # 오른쪽: 납부 내역 입력 (엑셀 vs 직접 입력 탭)
        pay_input_group = QGroupBox("2. 납부 내역 입력")
        pay_input_layout = QVBoxLayout(pay_input_group)
        
        self.pay_tabs = QTabWidget()
        
        # 탭 1: 엑셀 파일 업로드
        excel_tab_widget = QWidget()
        excel_tab_layout = QVBoxLayout(excel_tab_widget)
        self.bank_drop = DragDropWidget("엑셀 파일 드롭", "거래 내역 파일을 드래그하거나 선택하세요", self)
        self.bank_drop.btn_browse.clicked.connect(self.browse_statement)
        self.bank_drop.file_dropped.connect(self.load_statement_data)
        excel_tab_layout.addWidget(self.bank_drop)
        self.pay_tabs.addTab(excel_tab_widget, "📁 엑셀 파일 업로드")
        
        # 탭 2: 낸 사람 직접 입력
        direct_tab_widget = QWidget()
        direct_tab_layout = QVBoxLayout(direct_tab_widget)
        self.txt_payments = QTextEdit()
        self.txt_payments.setPlaceholderText("여기에 낸 사람 명단을 한 줄에 한 명씩 붙여넣으세요.\n예시 1 (이름만 - 기준금액 납부 처리):\n정율\n박재관\n\n예시 2 (이름 금액 - 개별 납부액 처리):\n정율 25000\n박재관 50000")
        direct_tab_layout.addWidget(self.txt_payments)
        self.pay_tabs.addTab(direct_tab_widget, "✍️ 낸 사람 직접 입력")
        
        self.pay_tabs.currentChanged.connect(self.on_pay_tab_changed)
        pay_input_layout.addWidget(self.pay_tabs)
        
        files_layout.addWidget(member_group)
        files_layout.addWidget(pay_input_group)
        main_layout.addLayout(files_layout)
        
        # 2. 대조 설정 및 컬럼 선택 영역 (중간)
        config_group = QGroupBox("3. 대조 조건 및 설정")
        config_layout = QHBoxLayout(config_group)
        
        form_layout1 = QFormLayout()
        self.txt_due_amount = QLineEdit("25000")
        self.txt_due_amount.setPlaceholderText("예: 25000")
        form_layout1.addRow("기준 납부 금액 (원):", self.txt_due_amount)
        
        form_layout2 = QFormLayout()
        self.combo_name_col = QComboBox()
        self.combo_name_col.addItem("파일을 먼저 로드하세요")
        form_layout2.addRow("입금자명 컬럼:", self.combo_name_col)
        
        form_layout3 = QFormLayout()
        self.combo_amount_col = QComboBox()
        self.combo_amount_col.addItem("파일을 먼저 로드하세요")
        form_layout3.addRow("입금금액 컬럼:", self.combo_amount_col)
        
        config_layout.addLayout(form_layout1, 2)
        config_layout.addLayout(form_layout2, 3)
        config_layout.addLayout(form_layout3, 3)
        
        self.btn_run = QPushButton("⚡ 대조 실행하기")
        self.btn_run.setStyleSheet("""
            QPushButton {
                background-color: #2ecc71;
                color: white;
                font-weight: bold;
                font-size: 13px;
                padding: 10px;
                border-radius: 6px;
            }
            QPushButton:hover {
                background-color: #27ae60;
            }
        """)
        self.btn_run.clicked.connect(self.run_matching)
        config_layout.addWidget(self.btn_run, 2)
        
        main_layout.addWidget(config_group)
        
        # 3. 대조 결과 탭 영역 (하단)
        self.tabs = QTabWidget()
        
        self.table_unpaid = QTableWidget()
        self.table_unpaid.setColumnCount(5)
        self.table_unpaid.setHorizontalHeaderLabels(["부원 이름", "목표 납부액", "누적 납부액", "미납 금액", "미납 횟수"])
        self.table_unpaid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        
        self.table_unidentified = QTableWidget()
        self.table_unidentified.setColumnCount(4)
        self.table_unidentified.setHorizontalHeaderLabels(["행 번호", "기록된 입금자명", "정제된 이름", "입금 금액"])
        self.table_unidentified.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        
        self.table_paid = QTableWidget()
        self.table_paid.setColumnCount(3)
        self.table_paid.setHorizontalHeaderLabels(["부원 이름", "목표 납부액", "누적 납부액"])
        self.table_paid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        
        self.tabs.addTab(self.table_unpaid, "❌ 미납자 목록")
        self.tabs.addTab(self.table_unidentified, "❓ 미확인 입금 내역")
        self.tabs.addTab(self.table_paid, "✅ 완납자 목록")
        
        main_layout.addWidget(self.tabs)
        
        # 테이블 컬럼 헤더 클릭 시 오름차순/내림차순 정렬 활성화
        self.table_unpaid.setSortingEnabled(True)
        self.table_unidentified.setSortingEnabled(True)
        self.table_paid.setSortingEnabled(True)

    def apply_theme(self):
        """
        현대적이고 프리미엄한 그레이-블루 계열의 테마를 적용합니다.
        """
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f6fa;
            }
            QWidget {
                font-family: 'Malgun Gothic', sans-serif;
                font-size: 12px;
                color: #2c3e50;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #dcdde1;
                border-radius: 6px;
                margin-top: 6px;
                padding-top: 10px;
                background-color: white;
            }
            QGroupBox:title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            QLineEdit, QComboBox {
                border: 1px solid #ccc;
                border-radius: 4px;
                padding: 5px;
                background-color: #ffffff;
            }
            QLineEdit:focus, QComboBox:focus {
                border: 1px solid #3498db;
            }
            QTabWidget::pane {
                border: 1px solid #dcdde1;
                border-radius: 4px;
                background: white;
            }
            QTabBar::tab {
                background: #f1f2f6;
                border: 1px solid #dcdde1;
                border-bottom-color: none;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                padding: 8px 16px;
                margin-right: 2px;
                color: #57606f;
            }
            QTabBar::tab:selected, QTabBar::tab:hover {
                background: white;
                border-bottom-color: white;
                color: #2f3542;
                font-weight: bold;
            }
            QTableWidget {
                border: none;
                gridline-color: #f1f2f6;
                background-color: white;
            }
            QHeaderView::section {
                background-color: #f1f2f6;
                padding: 6px;
                border: 1px solid #dcdde1;
                font-weight: bold;
            }
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
                color: #7f8c8d;
            }
        """)

    def browse_members(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "부원 명단 파일 열기", "", "엑셀 파일 (*.xlsx *.xls);;텍스트 파일 (*.txt);;모든 파일 (*.*)")
        if file_path:
            self.member_drop.set_file(file_path)
            self.load_members_data(file_path)
            
    def browse_statement(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "거래 내역 파일 열기", "", "엑셀 파일 (*.xlsx *.xls);;CSV 파일 (*.csv);;텍스트 파일 (*.txt);;모든 파일 (*.*)")
        if file_path:
            self.bank_drop.set_file(file_path)
            self.load_statement_data(file_path)
            
    def load_members_data(self, file_path):
        try:
            self.members = load_members(file_path)
            QMessageBox.information(self, "성공", f"부원 명단을 성공적으로 로드했습니다. (총 {len(self.members)}명)")
        except Exception as e:
            import traceback
            QMessageBox.critical(self, "오류", f"명단 로드 실패:\n{str(e)}\n\n상세 정보:\n{traceback.format_exc()}")
            
    def load_statement_data(self, file_path):
        try:
            self.df_statement = load_bank_statement(file_path)
            
            # 드롭다운 컬럼 리스트 초기화
            self.combo_name_col.clear()
            self.combo_amount_col.clear()
            
            cols = list(self.df_statement.columns)
            self.combo_name_col.addItems(cols)
            self.combo_amount_col.addItems(cols)
            
            # 지능형 컬럼 추천 적용
            name_guess, amount_guess = find_likely_columns(self.df_statement)
            if name_guess in cols:
                self.combo_name_col.setCurrentText(name_guess)
            if amount_guess in cols:
                self.combo_amount_col.setCurrentText(amount_guess)
                
            QMessageBox.information(self, "성공", f"거래 내역을 성공적으로 로드했습니다. (총 {len(self.df_statement)}행)")
        except Exception as e:
            import traceback
            QMessageBox.critical(self, "오류", f"거래 내역 로드 실패:\n{str(e)}\n\n상세 정보:\n{traceback.format_exc()}")

    def on_pay_tab_changed(self, index):
        # index 0: 엑셀 업로드, index 1: 직접 입력
        is_excel = (index == 0)
        self.combo_name_col.setEnabled(is_excel)
        self.combo_amount_col.setEnabled(is_excel)

    def run_matching(self):
        # 1. 부원 명단 파싱
        member_text = self.txt_members.toPlainText().strip()
        if not member_text:
            QMessageBox.warning(self, "경고", "부원 명단을 입력해 주세요.")
            return
        self.members = [line.strip() for line in member_text.split('\n') if line.strip()]
        
        # 2. 기준 회비 파싱
        try:
            due_amount = int(self.txt_due_amount.text().replace(',', '').strip())
        except ValueError:
            QMessageBox.warning(self, "경고", "기준 납부 금액을 올바른 숫자로 입력해 주세요.")
            return
            
        # 3. 납부 내역 방식 분기 처리
        active_tab_idx = self.pay_tabs.currentIndex()
        
        if active_tab_idx == 0:
            # [방식 A] 엑셀 파일 로드 방식
            if self.df_statement is None:
                QMessageBox.warning(self, "경고", "거래 내역 엑셀 파일을 먼저 로드해 주세요.")
                return
            name_col = self.combo_name_col.currentText()
            amount_col = self.combo_amount_col.currentText()
        else:
            # [방식 B] 낸 사람 직접 텍스트 입력 방식
            payment_text = self.txt_payments.toPlainText().strip()
            if not payment_text:
                QMessageBox.warning(self, "경고", "납부한 사람 명단을 입력해 주세요.")
                return
                
            data = []
            for line in payment_text.split('\n'):
                line = line.strip()
                if not line:
                    continue
                tokens = line.split()
                if len(tokens) >= 2:
                    # 마지막 토큰이 금액(숫자)인지 검사하여 파싱
                    try:
                        name = " ".join(tokens[:-1])
                        amount = int(tokens[-1].replace(',', '').replace('원', '').strip())
                        data.append({'입금자명': name, '입금금액': amount})
                    except ValueError:
                        # 금액 파싱 실패 시 전체를 이름으로 보고 기준 회비 적용
                        data.append({'입금자명': line, '입금금액': due_amount})
                else:
                    # 이름만 입력된 경우 기준 회비 적용
                    data.append({'입금자명': line, '입금금액': due_amount})
                    
            # 대조 로직 재사용을 위해 임시 DataFrame 빌드
            self.df_statement = pd.DataFrame(data)
            name_col = '입금자명'
            amount_col = '입금금액'
            
        try:
            # 대조 로직 실행
            self.match_results = match_deposits(
                self.members, self.df_statement, due_amount, name_col, amount_col
            )
            
            # 테이블 시각화 업데이트
            self.update_result_tables()
            
            QMessageBox.information(self, "성공", "대조 처리가 완료되었습니다!")
        except Exception as e:
            QMessageBox.critical(self, "오류", f"대조 실행 중 오류가 발생했습니다:\n{str(e)}")

    def update_result_tables(self):
        if not self.match_results:
            return
            
        # 데이터를 삽입하는 도중에 실시간으로 정렬이 일어나 행이 꼬이는 것을 방지하기 위해 일시 차단
        self.table_unpaid.setSortingEnabled(False)
        self.table_unidentified.setSortingEnabled(False)
        self.table_paid.setSortingEnabled(False)
        
        # 1. 미납자 테이블
        unpaid = self.match_results['unpaid']
        self.table_unpaid.setRowCount(len(unpaid))
        for i, item in enumerate(unpaid):
            self.table_unpaid.setItem(i, 0, QTableWidgetItem(item['name']))
            self.table_unpaid.setItem(i, 1, NumericTableWidgetItem(f"{item['required_amount']:,}원"))
            self.table_unpaid.setItem(i, 2, NumericTableWidgetItem(f"{item['paid_amount']:,}원"))
            self.table_unpaid.setItem(i, 3, NumericTableWidgetItem(f"{item['unpaid_amount']:,}원"))
            self.table_unpaid.setItem(i, 4, NumericTableWidgetItem(f"{item['unpaid_count']}회"))
            
        # 2. 미확인 입금자 테이블
        unidentified = self.match_results['unidentified']
        self.table_unidentified.setRowCount(len(unidentified))
        for i, item in enumerate(unidentified):
            self.table_unidentified.setItem(i, 0, NumericTableWidgetItem(str(item['index'] + 1)))
            self.table_unidentified.setItem(i, 1, QTableWidgetItem(item['raw_name']))
            self.table_unidentified.setItem(i, 2, QTableWidgetItem(item['cleaned_name']))
            self.table_unidentified.setItem(i, 3, NumericTableWidgetItem(f"{item['amount']:,}원"))
            
        # 3. 완납자 및 초과납부자 테이블
        paid = self.match_results['paid'] + self.match_results['overpaid']
        self.table_paid.setRowCount(len(paid))
        for i, item in enumerate(paid):
            name_text = item['name']
            if 'over_amount' in item:
                name_text += " (초과납부)"
            self.table_paid.setItem(i, 0, QTableWidgetItem(name_text))
            self.table_paid.setItem(i, 1, NumericTableWidgetItem(f"{item['required_amount']:,}원"))
            self.table_paid.setItem(i, 2, NumericTableWidgetItem(f"{item['paid_amount']:,}원"))
            
        # 데이터 로드 후 정렬 기능 다시 활성화
        self.table_unpaid.setSortingEnabled(True)
        self.table_unidentified.setSortingEnabled(True)
        self.table_paid.setSortingEnabled(True)

    def copy_notice_to_clipboard(self):
        if not self.match_results:
            return
        try:
            due_amount = int(self.txt_due_amount.text().replace(',', '').strip())
        except ValueError:
            due_amount = 0
            
        notice_text = generate_notice_text(self.match_results['unpaid'], due_amount)
        
        clipboard = QApplication.clipboard()
        clipboard.setText(notice_text)
        QMessageBox.information(self, "공지 복사 완료", "카톡 공지용 미납자 텍스트가 클립보드에 복사되었습니다!\n단톡방에 바로 붙여넣기(Ctrl+V) 하세요.")

    def export_results(self):
        if not self.match_results:
            return
            
        file_path, _ = QFileDialog.getSaveFileName(self, "대조 결과 엑셀 저장", "회비대조결과.xlsx", "엑셀 파일 (*.xlsx)")
        if not file_path:
            return
            
        try:
            # 엑셀 시트 다중 구성 내보내기
            with pd.ExcelWriter(file_path, engine='openpyxl') as writer:
                # 1. 미납자 데이터프레임
                unpaid_df = pd.DataFrame(self.match_results['unpaid'])
                if not unpaid_df.empty:
                    unpaid_df.columns = ['이름', '목표액', '납부액', '미납액', '미납횟수', '총횟수']
                unpaid_df.to_excel(writer, sheet_name='미납자 목록', index=False)
                
                # 2. 미확인 입금자
                unid_df = pd.DataFrame(self.match_results['unidentified'])
                if not unid_df.empty:
                    unid_df.columns = ['원래인덱스', '입금자명(원)', '정제이름', '입금액', '상태']
                unid_df.to_excel(writer, sheet_name='미확인 입금내역', index=False)
                
                # 3. 완납자 및 초과자
                paid_list = self.match_results['paid'] + self.match_results['overpaid']
                paid_df = pd.DataFrame(paid_list)
                if not paid_df.empty:
                    # 초과납부 열 매핑 대응
                    if 'over_amount' not in paid_df.columns:
                        paid_df['over_amount'] = 0
                    paid_df = paid_df[['name', 'required_amount', 'paid_amount', 'over_amount', 'required_count']]
                    paid_df.columns = ['이름', '목표액', '납부액', '초과액', '총횟수']
                paid_df.to_excel(writer, sheet_name='완납 및 초과납부자', index=False)
                
            QMessageBox.information(self, "성공", f"대조 결과가 성공적으로 저장되었습니다:\n{file_path}")
        except Exception as e:
            QMessageBox.critical(self, "오류", f"결과 엑셀 저장 중 오류가 발생했습니다:\n{str(e)}")

def main():
    app = QApplication(sys.argv)
    window = ChoonoApp()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
