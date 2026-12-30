# Asks for the news agent's API key (typed or pasted text is hidden), stores it on roompc and checks it with one cheap request.
# The key travels over ssh stdin only: it is not in a command line, a history file, a log or on the screen.
$ErrorActionPreference = "Stop"
$remote = "cd ~/.work/research/news-agent/code && RES_OPTIONS=timeout:1 ~/.work/shared/envs/news-agent/bin/python -m vektorix.adapters.news.key"
Write-Host ""
Write-Host "AI yangilik agenti uchun Claude Console kaliti"
Write-Host "Kalitni shu yerga qo'ying (Ctrl+V yoki o'ng tugma) va Enter bosing. Ekranda faqat yulduzchalar ko'rinadi."
$secure = Read-Host "Kalit" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) | ssh -o BatchMode=yes roompc "$remote save" }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
if ($LASTEXITCODE -ne 0) { Write-Host "Kalit saqlanmadi. Skriptni qayta ishga tushiring."; $null = Read-Host "Yopish uchun Enter"; exit 1 }
ssh -n -o BatchMode=yes roompc "$remote check"
if ($LASTEXITCODE -eq 0) { Write-Host "Tayyor: kalit ishlayapti." } else { Write-Host "Kalit saqlandi, lekin tekshiruv o'tmadi (yuqoridagi qatorga qarang)." }
$null = Read-Host "Yopish uchun Enter"
