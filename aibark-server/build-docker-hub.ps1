# Docker Image Build and Push Script - Docker Hub
# AIBark Server
#
# Features:
# - Build Docker image and push to Docker Hub
# - Auto-generate date-based version tag (format: yyyyMMdd or yyyyMMdd_N)
# - Tag with both 'latest' and version number
# - Support reading credentials from external config file
#
# Usage:
# 1. Run PowerShell as Administrator
# 2. Execute: .\build-docker-hub.ps1
# 3. Follow prompts or use dockerhub-pass.txt for credentials
#
# Credential File Format (dockerhub-pass.txt):
# Line 1: Docker Hub Username
# Line 2: Docker Hub Password or Access Token
#
# Prerequisites:
# - Docker Desktop installed and running
# - Docker Hub account

param(
    [string]$DockerUsername = 'yshtcn',
    [string]$DockerPassword = '',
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
    Write-Host "Docker Hub Build & Push" -ForegroundColor Green
    Write-Host "================================`n" -ForegroundColor Green

    # Check if Docker is running
    Write-Host "Checking Docker status..." -ForegroundColor Cyan
    $dockerCheck = docker version 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Docker is not running or not installed! Please start Docker Desktop first." -ForegroundColor Red
        exit 1
    }
    Write-Host "Docker is running" -ForegroundColor Green

    # Try to read configuration from dockerhub-pass.txt
    $passFile = Join-Path $scriptDir "dockerhub-pass.txt"
    if (Test-Path $passFile) {
        Write-Host "`nFound dockerhub-pass.txt, reading configuration..." -ForegroundColor Cyan
        try {
            $lines = Get-Content $passFile -ErrorAction Stop
            if ($lines.Count -ge 2) {
                if (-not $DockerUsername -or $DockerUsername -eq 'yshtcn') {
                    $fileUsername = $lines[0].Trim()
                    if ($fileUsername) {
                        $DockerUsername = $fileUsername
                    }
                }
                if (-not $DockerPassword) {
                    $DockerPassword = $lines[1].Trim()
                }
                Write-Host "Configuration loaded from file" -ForegroundColor Green
                Write-Host "  Username: $DockerUsername" -ForegroundColor Yellow
            } else {
                Write-Host "Warning: dockerhub-pass.txt does not contain enough lines (need 2 lines)" -ForegroundColor Yellow
            }
        } catch {
            Write-Host "Warning: Failed to read dockerhub-pass.txt: $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }

    # Get Docker Hub configuration (if not already set)
    if (-not $DockerUsername) {
        $DockerUsername = Read-Host -Prompt "`nEnter Docker Hub username"
    }
    if (-not $DockerPassword -and -not $NoLogin.IsPresent) {
        $securePassword = Read-Host -Prompt "Enter Docker Hub password or access token" -AsSecureString
        $DockerPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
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

    # Set image name (Docker Hub format: username/project)
    $imageName = "${DockerUsername}/${ProjectName}"
    Write-Host "Image name: $imageName" -ForegroundColor Cyan
    Write-Host "Tags: $version, latest`n" -ForegroundColor Cyan

    # Login to Docker Hub
    if (-not $NoLogin.IsPresent) {
        Write-Host "Logging in to Docker Hub..." -ForegroundColor Cyan
        # Use -p instead of --password-stdin to avoid encoding issues in Windows UTF-8 environments
        $loginResult = docker login -u $DockerUsername -p $DockerPassword 2>&1

        if ($LASTEXITCODE -ne 0) {
            Write-Host "Login failed: $loginResult" -ForegroundColor Red
            exit 1
        }
        Write-Host "Login successful" -ForegroundColor Green
    }

    # Build Docker image
    if ($NoCache.IsPresent) {
        Write-Host "`nBuilding Docker image (no cache)..." -ForegroundColor Cyan
        docker build --no-cache -t "${imageName}:${version}" -t "${imageName}:latest" .
    } else {
        Write-Host "`nBuilding Docker image..." -ForegroundColor Cyan
        docker build -t "${imageName}:${version}" -t "${imageName}:latest" .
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

        # Push latest tag
        Write-Host "`nPushing image ${imageName}:latest..." -ForegroundColor Cyan
        docker push "${imageName}:latest"

        if ($LASTEXITCODE -ne 0) {
            Write-Host "Latest tag push failed" -ForegroundColor Red
            exit 1
        }
        Write-Host "Latest tag pushed successfully" -ForegroundColor Green
    } else {
        Write-Host "`nSkipping push (-NoPush parameter specified)" -ForegroundColor Yellow
    }

    # Completion info
    Write-Host "`n================================" -ForegroundColor Green
    Write-Host "Build and push completed!" -ForegroundColor Green
    Write-Host "================================" -ForegroundColor Green
    Write-Host "`nImage tags:" -ForegroundColor Cyan
    Write-Host "  - ${imageName}:${version}" -ForegroundColor Yellow
    Write-Host "  - ${imageName}:latest" -ForegroundColor Yellow
    Write-Host "`nDocker Hub page:" -ForegroundColor Cyan
    Write-Host "  https://hub.docker.com/r/${imageName}" -ForegroundColor White
    Write-Host "`nUsage:" -ForegroundColor Cyan
    Write-Host "  docker pull ${imageName}:${version}" -ForegroundColor White
    Write-Host "  docker pull ${imageName}:latest" -ForegroundColor White
    Write-Host "`nDocker Run example:" -ForegroundColor Cyan
    Write-Host "  docker run -d -p 8000:8000 -v ./config:/app/config -v ./data:/app/data ${imageName}:latest" -ForegroundColor White
    Write-Host "`nDocker Compose example:" -ForegroundColor Cyan
    Write-Host "  image: ${imageName}:latest" -ForegroundColor White
    Write-Host "  volumes:" -ForegroundColor White
    Write-Host "    - ./config:/app/config" -ForegroundColor White
    Write-Host "    - ./data:/app/data" -ForegroundColor White

    # Ask to logout
    if (-not $NoLogin.IsPresent) {
        $logout = Read-Host "`nLogout from Docker Hub? (Y/n)"
        if ($logout -ne "n" -and $logout -ne "N") {
            docker logout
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
