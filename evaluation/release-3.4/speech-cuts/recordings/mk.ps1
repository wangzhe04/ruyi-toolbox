param([string]$dir)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($job in @(@('zh.txt','para_zh.wav','Microsoft Huihui Desktop',1), @('zh.txt','fast_zh.wav','Microsoft Huihui Desktop',4), @('en.txt','para_en.wav','Microsoft Zira Desktop',1))) {
  $text = [System.IO.File]::ReadAllText((Join-Path $dir $job[0]), [System.Text.Encoding]::UTF8) -replace "\r?\n", ' '
  $s.SelectVoice($job[2]); $s.Rate = $job[3]; $s.SetOutputToWaveFile((Join-Path $dir $job[1]), $f); $s.Speak($text); $s.SetOutputToNull()
  [System.IO.File]::WriteAllText((Join-Path $dir ($job[1] + '.txt')), $text, (New-Object System.Text.UTF8Encoding $false))
}
