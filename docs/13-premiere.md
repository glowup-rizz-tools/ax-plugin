# Premiere Pro 연결 안내 (개발팀용)

PD·영상 담당이 Claude로 프리미어 작업을 자동화할 때의 연결 방법, 위험, 준비 상태를 정리합니다. **프리미어가 설치돼 있지 않아도 준비할 수 있는 부분**까지 만들었고, 실제 연결은 아직 시험하지 못했습니다(이 컴퓨터에 Premiere가 없음).

## 지금 준비된 것
- `ax-premiere` 스킬과 `scripts/ax-premiere.py check`: Premiere 설치·버전, UXP Developer Tool, ffmpeg, Node.js, Aside 등록 상태를 **읽기만** 하고 다음 할 일을 알려 줍니다. 설치는 하지 않습니다.
- 시험: `test/test_premiere.py`(8개, 가짜 설치 폴더로 확인). 실제 Premiere는 확인하지 못했습니다.
- Windows 경로(`Program Files\Adobe\Adobe Premiere Pro*`)는 코드로만 처리했고 실제 확인은 없습니다. Windows에서는 버전을 읽지 못해 "앱에서 확인" 안내가 나옵니다.

## 연결 방법 세 가지
| | 방법 | 장점 | 단점 | 권장 |
|---|---|---|---|---|
| 1 | **파일 주고받기**: Claude가 자막(SRT), 편집점·마커 목록, 편집 정보 파일을 만들고 직원이 Premiere에서 가져옴 | Premiere 안을 건드리지 않아 안전·안정적, 버전을 가리지 않음, 설치 도구 없음 | 가져오기는 직원이 직접 함 | **여기서 시작** |
| 2 | **UXP 확장 + MCP**: Claude가 시퀀스·클립·마커를 직접 조작 | 자동화 폭이 넓음 | 공식 제품이 아닌 커뮤니티 도구. 프로젝트 전체를 다룰 수 있음. Premiere 25.6 이상과 UXP Developer Tool 필요 | 검증 후 일부 직원에게만 |
| 3 | **Aside 컴퓨터 사용**: 화면을 보고 클릭 | 어떤 앱이든 가능 | 느리고 화면 변화에 약함. 사람이 컴퓨터 사용을 직접 켜야 함 | 보조 수단 |

## 2번(UXP·MCP)에 대해 확인한 것과 못 한 것
- Adobe는 Premiere의 확장 방식을 UXP로 옮기는 중이고, 공식 변경 이력상 UXP는 **Premiere 25.6**부터 제공됩니다. 공식 문서: [Premiere UXP API](https://developer.adobe.com/premiere-pro/uxp). 예전 ExtendScript보다 지원 범위가 좁다는 커뮤니티 글이 있습니다(텍스트·MOGRT 속성 접근 등 일부 기능 부재).
- 커뮤니티가 만든 Premiere MCP가 여러 개 있습니다(검색 결과 기준, **유지 상태·라이선스·안전성은 확인하지 못했습니다**): [stxss/premiere-mcp](https://github.com/stxss/premiere-mcp), [CaYatur/PremiereProMCP](https://github.com/CaYatur/PremiereProMCP), [johnstk/stocker-premiere](https://github.com/johnstk/stocker-premiere), [andrisgauracs/Premiere-Claude-Plugin](https://github.com/andrisgauracs/Premiere-Claude-Plugin)(편집은 명시적 옵션을 줘야 하는 읽기 전용 기본값), [leancoderkavy/premiere-pro-mcp](https://github.com/leancoderkavy/premiere-pro-mcp). 이 중 어느 것도 이 플러그인에 넣거나 설치하지 않았습니다.
- 대부분 `claude mcp add` 한 번과 UXP Developer Tool로 패널을 불러오는 방식입니다. 연결하면 Claude가 프로젝트 전체를 다룰 수 있다고 안내하는 도구도 있습니다.

### 서드파티 Premiere MCP를 쓰기 전 검증 체크리스트
- [ ] 저장소 소유자·최근 커밋·이슈 처리 상태(방치된 도구 제외)
- [ ] 라이선스가 회사 사용을 허용하는가
- [ ] 코드에서 외부로 데이터를 보내는 곳이 없는가(네트워크 호출, 원격 로그)
- [ ] 파일·프로젝트를 지우거나 덮어쓰는 도구가 있는가, 읽기 전용 기본값이 있는가
- [ ] 의존 패키지(npm)와 설치 스크립트 확인, 버전 고정
- [ ] 시험용 프로젝트 **복사본**에서 먼저 실행해 되돌리기 가능한지 확인
- [ ] 직원이 직접 설치하지 않게 개발팀이 정한 버전만 배포
- [ ] 대화 원문에 영상 속 개인정보·자막이 남는 점을 법무와 확인

## 직원에게 줄 안내(요약)
- 프리미어 작업은 **복사본**에서 시작하세요. 원본 프로젝트·영상은 덮어쓰지 않습니다.
- 출연자·고객 개인정보가 나오는 영상과 자막은 Claude 대화에 붙이지 마세요(대화 원문은 회사 기록에 남습니다).
- 검증되지 않은 Premiere 연결 도구를 직접 설치하지 마세요.
- Premiere 설치와 업데이트는 회사 Adobe 계정으로 Creative Cloud 앱에서 합니다.

## 아직 확인하지 못한 것
- 실제 Premiere에서의 `check` 결과(버전 읽기, UXP Developer Tool 경로 패턴)
- 위 도구들의 실제 동작·안전성, Aside 컴퓨터 사용으로 Premiere를 조작할 때의 성능
- 파일 주고받기용 변환 도구(자막·편집점 파일 생성)는 아직 만들지 않았습니다. 다음 단계 후보입니다.
