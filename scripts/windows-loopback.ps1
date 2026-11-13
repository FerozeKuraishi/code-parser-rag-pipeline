# Byte-preserving stdio connection to Windows loopback. Used only by wsl-loopback.py.
param([Parameter(Mandatory=$true)][ValidateSet(5432,11434)][int]$Port)
$ErrorActionPreference = 'Stop'
$kbClient = [Net.Sockets.TcpClient]::new()
try {
    $kbClient.Connect('127.0.0.1', $Port)
    $kbNetwork = $kbClient.GetStream()
    $kbInput = [Console]::OpenStandardInput()
    $kbOutput = [Console]::OpenStandardOutput()
    $kbToNetwork = $kbInput.CopyToAsync($kbNetwork)
    $kbToOutput = $kbNetwork.CopyToAsync($kbOutput)
    $kbFirst = [Threading.Tasks.Task]::WaitAny(@($kbToNetwork, $kbToOutput))
    if ($kbFirst -eq 0) {
        $kbClient.Client.Shutdown([Net.Sockets.SocketShutdown]::Send)
        $kbToOutput.GetAwaiter().GetResult()
    } else {
        $kbToOutput.GetAwaiter().GetResult()
    }
    $kbOutput.Flush()
} finally {
    $kbClient.Dispose()
}
