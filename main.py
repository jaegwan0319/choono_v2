import sys
import os

# 현재 폴더(choono_v2)를 sys.path에 추가하여 
# 모듈 간의 상대 경로 참조가 단독 실행 시에도 정상 동작하도록 보장합니다.
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

try:
    from app_gui import main
except ImportError:
    from choono_v2.app_gui import main

if __name__ == "__main__":
    main()
