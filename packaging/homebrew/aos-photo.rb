# Homebrew cask for AOS Photo.
# After the GitHub Release publishes SHA256SUMS.txt, replace the sha256
# placeholder with the hash for AOS-Photo-macOS-arm64.dmg.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.0.0"
  sha256 "0000000000000000000000000000000000000000000000000000000000000000"

  url "https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/AOS-Photo-macOS-#{arch}.dmg"
  name "AOS Photo"
  desc "Local photo editor for culling, editing, and exporting shoots"
  homepage "https://github.com/eyerke/aos-photo-community"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: ">= :monterey"

  app "AOS Photo.app"

  zap trash: [
    "~/Library/Application Support/AOS Photo",
    "~/Library/Application Support/app.aos.photo",
    "~/Library/Caches/AOS Photo",
    "~/Library/Caches/app.aos.photo",
    "~/Library/HTTPStorages/app.aos.photo",
    "~/Library/Logs/AOS Photo",
    "~/Library/Preferences/app.aos.photo.plist",
    "~/Library/Saved Application State/app.aos.photo.savedState",
    "~/Library/WebKit/app.aos.photo",
    "~/.aos-photo",
  ]

  caveats <<~EOS
    AOS Photo is Apple Silicon only and needs macOS 12 or newer.
    Open-source GitHub builds are ad-hoc signed unless the release was
    notarized. If macOS blocks the first launch, Control-click AOS Photo
    and choose Open.
  EOS
end
