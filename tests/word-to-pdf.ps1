# Convert a .docx to .pdf with the installed Microsoft Word, headlessly.
# Used by tests/check-regression.js only when build-resume.js reported no page
# count (LibreOffice absent). Word COM needs absolute paths.
param(
    [Parameter(Mandatory = $true)][string]$Docx,
    [Parameter(Mandatory = $true)][string]$Out
)

$ErrorActionPreference = 'Stop'
$wdFormatPDF = 17

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $document = $word.Documents.Open($Docx, $false, $true)  # ReadOnly
    try {
        $document.SaveAs([ref]$Out, [ref]$wdFormatPDF)
    }
    finally {
        $document.Close([ref]0)  # wdDoNotSaveChanges
    }
}
finally {
    $word.Quit()
}

if (-not (Test-Path -LiteralPath $Out)) {
    throw "Word did not write $Out"
}
