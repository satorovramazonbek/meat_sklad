; Go'sht Sklad — Windows o'rnatuvchisi (NSIS).  tools/build_exe.sh avtomatik yig'adi:
;   makensis -DROOT=<loyiha> -DVERSION=1.0.0 tools/installer.nsi  ->  dist/GoshtSklad_Setup.exe
; Administrator huquqi kerak emas: foydalanuvchi papkasiga o'rnatiladi (%LOCALAPPDATA%\Programs\GoshtSklad).
; Ma'lumotlar (%APPDATA%\GoshtSklad) o'chirishda ham saqlanib qoladi.

Unicode true
SetCompressor /SOLID lzma

!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!define APPNAME "Go'sht Sklad"
!define EXE "GoshtSklad.exe"
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\GoshtSklad"
!define MUTEX "Local\GoshtSkladSingleInstance"

Name "${APPNAME}"
!ifdef PRESET
OutFile "${ROOT}/dist/GoshtSklad_Setup_ulangan.exe"
!else
OutFile "${ROOT}/dist/GoshtSklad_Setup.exe"
!endif
InstallDir "$LOCALAPPDATA\Programs\GoshtSklad"
RequestExecutionLevel user
BrandingText "${APPNAME} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APPNAME}"
VIAddVersionKey "FileDescription" "${APPNAME} — o'rnatuvchi"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "${APPNAME}"

!include "MUI2.nsh"
!define MUI_ICON "${ROOT}/desktop/app.ico"
!define MUI_UNICON "${ROOT}/desktop/app.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "${APPNAME} ${VERSION}"
!define MUI_WELCOMEPAGE_TEXT "Go'sht do'koni uchun ombor va kassa dasturi.$\r$\n$\r$\nDastur kompyuterga o'rnatiladi, rabochiy stolda va Pusk menyusida belgi yaratiladi. Eski versiya bo'lsa, ustiga yangilanadi — ma'lumotlaringiz saqlanib qoladi.$\r$\n$\r$\nDavom etish uchun «Keyingi» tugmasini bosing."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Dasturni hozir ochish"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Uzbek"

; Dastur ochiq bo'lsa — yopishni so'raymiz (fayllar band bo'lmasin)
!macro WaitAppClosed
  wait_closed:
    System::Call 'kernel32::OpenMutexW(i 0x00100000, i 0, w "${MUTEX}") p .r0'
    ${If} $0 P<> 0
      System::Call 'kernel32::CloseHandle(p r0)'
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${APPNAME} hozir ochiq.$\r$\nDasturni yoping va «Повтор / Qayta urinish» ni bosing." IDRETRY wait_closed
      Abort
    ${EndIf}
!macroend
!include "LogicLib.nsh"

Section "Install"
  !insertmacro WaitAppClosed
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\_internal"          ; eski versiyaning kutubxonalari qolmasin
  File /r "${ROOT}/dist/GoshtSklad/*.*"
  WriteUninstaller "$INSTDIR\uninstall.exe"

  CreateShortcut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0
  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortcut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\${EXE}" 0
  CreateShortcut "$SMPROGRAMS\${APPNAME}\O'chirish.lnk" "$INSTDIR\uninstall.exe"
  Delete "$SMPROGRAMS\${APPNAME}.lnk"   ; zip-versiya yaratgan eski yorliq

  WriteRegStr HKCU "${REGKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${REGKEY}" "Publisher" "${APPNAME}"
  WriteRegStr HKCU "${REGKEY}" "DisplayIcon" "$INSTDIR\${EXE}"
  WriteRegStr HKCU "${REGKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${REGKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${REGKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${REGKEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${REGKEY}" "EstimatedSize" 60000
SectionEnd

Section "Uninstall"
  !insertmacro WaitAppClosed
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APPNAME}"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${REGKEY}"
  ; Ma'lumotlar (%APPDATA%\GoshtSklad: baza va zaxiralar) ataylab o'chirilmaydi.
SectionEnd

!ifdef PRESET
; Ulanish kodi joylangan o'rnatuvchi: muvaffaqiyatli o'rnatilgach o'zini o'chiradi (kod baribir bir martalik).
Function .onInstSuccess
  ExecShell "open" "$SYSDIR\cmd.exe" '/c ping -n 4 127.0.0.1 >nul & del /f /q "$EXEPATH"' SW_HIDE
FunctionEnd
!endif
