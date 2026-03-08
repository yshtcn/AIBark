# Docker Image Build and Push Script - Gitea Container Registry (BETA)
# AIBark Server
#
# Features:
# - Build Docker image and push to Gitea container registry
# - Auto-generate date-based version tag (format: yyyyMMdd or yyyyMMdd_N)
# - Tag with 'beta' instead of 'latest' (for testing before production)
# - Support reading credentials from external config file
#
# Usage:
# 1. Run PowerShell as Administrator
# 2. Execute: .\build-docker-gitea.ps1
# 3. Follow prompts to input Gitea server, username, password and version
#
# Credential File Format (gitea-pass.txt):
# Line 1: Gitea server address (e.g., gitea.example.com)
# Line 2: Username
# Line 3: Password
#
# Prerequisites:
# - Docker Desktop installed and running
# - Access to Gitea container registry

param(
    [string]$GiteaServer = '',
    [string]$GiteaUsername = '',
    [string]$GiteaPassword = '',
    [string]$ProjectName = 'aibark',
    [switch]$NoLogin,
    [switch]$NoPush,
    [switch]$NoCache
)

$ErrorActionPreference = "Continue"

# Check if running as Administrator
if (-NOT ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")) {
    Write-Host "This script requires Administrator privileges" -ForegroundColor Yellow
    $response = Read-Host "Restart script as Administrator? (Y/n)"
    if ($response -ne "n" -and $response -ne "N") {
        Start-Process powershell -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"" -Verb RunAs
        exit
    } else {
        Write-Host "Continuing with current privileges..." -ForegroundColor Yellow
    }
}

try {
    # Switch to script directory
    $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
    if ($scriptDir) {
        Set-Location $scriptDir
    }
    Write-Host "Current directory: $(Get-Location)" -ForegroundColor Cyan

    Write-Host "`n================================" -ForegroundColor Green
    Write-Host "AIBark Server" -ForegroundColor Green
    Write-Host "Docker Image Build & Push (Gitea BETA)" -ForegroundColor Green
    Write-Host "================================`n" -ForegroundColor Green

    # Check if Docker is running
    Write-Host "Checking Docker status..." -ForegroundColor Cyan
    $dockerCheck = docker version 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker is not running or not installed! Please start Docker Desktop first." -ForegroundColor Red
        exit 1
    }
    Write-Host "Docker is running" -ForegroundColor Green

    # Try to read configuration from gitea-pass.txt
    $passFile = Join-Path $scriptDir "gitea-pass.txt"
    if (Test-Path $passFile) {
        Write-Host "`nFound gitea-pass.txt, reading configuration..." -ForegroundColor Cyan
        try {
            $lines = Get-Content $passFile -ErrorAction Stop
            if ($lines.Count -ge 3) {
                if (-not $GiteaServer) {
                    $GiteaServer = $lines[0].Trim()
                }
                if (-not $GiteaUsername) {
                    $GiteaUsername = $lines[1].Trim()
                }
                if (-not $GiteaPassword) {
                    $GiteaPassword = $lines[2].Trim()
                }
                Write-Host "Configuration loaded from file" -ForegroundColor Green
                Write-Host "  Server: $GiteaServer" -ForegroundColor Yellow
                Write-Host "  Username: $GiteaUsername" -ForegroundColor Yellow
            } else {
                Write-Host "Warning: gitea-pass.txt does not contain enough lines (need 3 lines)" -ForegroundColor Yellow
            }
        } catch {
            Write-Host "Warning: Failed to read gitea-pass.txt: $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }

    # Get Gitea configuration (if not already set)
    if (-not $GiteaServer) {
        $GiteaServer = Read-Host -Prompt "`nEnter Gitea server address (e.g., gitea.example.com)"
    }
    if (-not $GiteaUsername) {
        $GiteaUsername = Read-Host -Prompt "Enter Gitea username"
    }
    if (-not $GiteaPassword -and -not $NoLogin.IsPresent) {
        $securePassword = Read-Host -Prompt "Enter Gitea password" -AsSecureString
        $GiteaPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
        )
    }

    # Generate version number
    $dateTime = Get-Date -Format "yyyyMMdd"
    Write-Host "`nCurrent date: $dateTime" -ForegroundColor Yellow
    $revision = Read-Host -Prompt "Enter today's build number (press Enter if this is the first build today)"

    if ([string]::IsNullOrWhiteSpace($revision)) {
        $version = $dateTime
    } else {
        $version = "${dateTime}_${revision}"
    }
    Write-Host "Version: $version" -ForegroundColor Yellow

    # Set image name
    $imageName = "${GiteaServer}/${GiteaUsername}/${ProjectName}"
    Write-Host "Image name: $imageName" -ForegroundColor Cyan
    Write-Host "Tags: $version, beta`n" -ForegroundColor Cyan

    # Login to Gitea container registry
    if (-not $NoLogin.IsPresent) {
        Write-Host "Logging in to Gitea container registry..." -ForegroundColor Cyan
        # Use -p instead of --password-stdin to avoid encoding issues in Windows UTF-8 environments
        $loginResult = docker login $GiteaServer -u $GiteaUsername -p $GiteaPassword 2>&1
        
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Login failed: $loginResult" -ForegroundColor Red
            exit 1
        }
        Write-Host "Login successful" -ForegroundColor Green
    }

    # Build Docker image
    if ($NoCache.IsPresent) {
        Write-Host "`nBuilding Docker image (no cache)..." -ForegroundColor Cyan
        docker build --no-cache -t "${imageName}:${version}" -t "${imageName}:beta" .
    } else {
        Write-Host "`nBuilding Docker image..." -ForegroundColor Cyan
        docker build -t "${imageName}:${version}" -t "${imageName}:beta" .
    }
    
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker image build failed" -ForegroundColor Red
        exit 1
    }
    Write-Host "Docker image built successfully" -ForegroundColor Green

    # Push images
    if (-not $NoPush.IsPresent) {
        # Push version tag
        Write-Host "`nPushing image ${imageName}:${version}..." -ForegroundColor Cyan
        docker push "${imageName}:${version}"
        
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Image push failed" -ForegroundColor Red
            exit 1
        }
        Write-Host "Version tag pushed successfully" -ForegroundColor Green

        # Push beta tag
        Write-Host "`nPushing image ${imageName}:beta..." -ForegroundColor Cyan
        docker push "${imageName}:beta"
        
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Beta tag push failed" -ForegroundColor Red
            exit 1
        }
        Write-Host "Beta tag pushed successfully" -ForegroundColor Green
    } else {
        Write-Host "`nSkipping push (-NoPush parameter specified)" -ForegroundColor Yellow
    }

    # Completion info
    Write-Host "`n================================" -ForegroundColor Green
    Write-Host "Build and push completed!" -ForegroundColor Green
    Write-Host "================================" -ForegroundColor Green
    Write-Host "`nImage tags:" -ForegroundColor Cyan
    Write-Host "  - ${imageName}:${version}" -ForegroundColor Yellow
    Write-Host "  - ${imageName}:beta" -ForegroundColor Yellow
    Write-Host "`nUsage:" -ForegroundColor Cyan
    Write-Host "  docker pull ${imageName}:${version}" -ForegroundColor White
    Write-Host "  docker pull ${imageName}:beta" -ForegroundColor White
    Write-Host "`nDocker Run example:" -ForegroundColor Cyan
    Write-Host "  docker run -d -p 8000:8000 -v ./config:/app/config -v ./data:/app/data ${imageName}:beta" -ForegroundColor White
    Write-Host "`nDocker Compose example:" -ForegroundColor Cyan
    Write-Host "  image: ${imageName}:beta" -ForegroundColor White
    Write-Host "  volumes:" -ForegroundColor White
    Write-Host "    - ./config:/app/config" -ForegroundColor White
    Write-Host "    - ./data:/app/data" -ForegroundColor White

    # Ask to logout
    if (-not $NoLogin.IsPresent) {
        $logout = Read-Host "`nLogout from Gitea container registry? (Y/n)"
        if ($logout -ne "n" -and $logout -ne "N") {
            docker logout $GiteaServer
            Write-Host "Logged out successfully" -ForegroundColor Green
        }
    }

} catch {
    Write-Host "`n================================" -ForegroundColor Red
    Write-Host "Error occurred!" -ForegroundColor Red
    Write-Host "================================" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host $_.ScriptStackTrace -ForegroundColor Yellow
    exit 1
}

Write-Host "`nPress Enter to exit..." -ForegroundColor Gray
$null = Read-Host
