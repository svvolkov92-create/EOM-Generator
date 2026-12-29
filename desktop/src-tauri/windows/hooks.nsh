; Модуль расчёта прежней версии убирается целиком, чтобы файлы двух версий не смешались.
!macro NSIS_HOOK_PREINSTALL
  RMDir /r "$INSTDIR\engine"
!macroend
