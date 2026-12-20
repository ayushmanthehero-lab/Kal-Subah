$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Data.Pdf.PdfDocument,Windows.Data.Pdf,ContentType=WindowsRuntime]
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$operations = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1
}
$taskMethod = $operations | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation' + [char]96 + '1' } | Select-Object -First 1
$actionMethod = $operations | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
function Wait-RecognitionTask($operation,[Type]$type) {
    $method = if ($type) { $taskMethod.MakeGenericMethod($type) } else { $actionMethod }
    $task = $method.Invoke($null,@($operation))
    if (!$task.Wait(15000)) { throw 'Windows recognition timed out' }
    if ($type) { $task.Result }
}
$language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag -like 'en*' } | Select-Object -First 1
if (!$language) { exit 12 }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if (!$engine) { exit 12 }
$inputStream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
$writer = [Windows.Storage.Streams.DataWriter]::new($inputStream)
$writer.WriteBytes([IO.File]::ReadAllBytes($env:KS_SCAN_PDF))
$null = Wait-RecognitionTask ($writer.StoreAsync()) ([uint32])
$null = $writer.DetachStream()
$writer.Dispose()
$inputStream.Seek(0)
if ($env:KS_IMAGE -eq "1") {
    $decoder = Wait-RecognitionTask ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($inputStream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    if ($decoder.PixelWidth -gt 6000 -or $decoder.PixelHeight -gt 6000 -or ([double]$decoder.PixelWidth * $decoder.PixelHeight) -gt 16000000) { exit 13 }
    $bitmap = Wait-RecognitionTask ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    try {
        $result = Wait-RecognitionTask ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
        [Console]::Write((ConvertTo-Json -InputObject @(($result.Lines.Text -join [Environment]::NewLine)) -Compress))
    } finally {
        $bitmap.Dispose()
        $inputStream.Dispose()
    }
    exit 0
}
$pdf = Wait-RecognitionTask ([Windows.Data.Pdf.PdfDocument]::LoadFromStreamAsync($inputStream)) ([Windows.Data.Pdf.PdfDocument])
if ($pdf.PageCount -lt 1 -or $pdf.PageCount -gt 25) { exit 13 }
$pages = @()
for ($i=0; $i -lt $pdf.PageCount; $i++) {
    $page = $pdf.GetPage($i)
    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    $bitmap = $null
    try {
        $opts = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
        $scale = 2400 / [Math]::Max([double]$page.Size.Width,[double]$page.Size.Height)
        $opts.DestinationWidth = [uint32]($page.Size.Width * $scale)
        $opts.DestinationHeight = [uint32]($page.Size.Height * $scale)
        Wait-RecognitionTask ($page.RenderToStreamAsync($stream,$opts)) $null
        $stream.Seek(0)
        $decoder = Wait-RecognitionTask ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-RecognitionTask ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Wait-RecognitionTask ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $pages += ($result.Lines.Text -join [Environment]::NewLine)
    } finally {
        if ($bitmap) { $bitmap.Dispose() }
        $stream.Dispose()
        $page.Dispose()
    }
}
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::Write((ConvertTo-Json -InputObject $pages -Compress))

