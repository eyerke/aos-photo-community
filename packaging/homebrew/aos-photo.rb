# Homebrew cask for AOS Photo.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.0.0"
  sha256 "bfb35545e308789f72920382f01856d64134f307a80319386d1deb3284166edf"

  url "https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/AOS-Photo-macOS-#{arch}.dmg"
  name "AOS Photo"
  desc "Local photo editor for culling, editing, and exporting shoots"
  homepage "https://github.com/eyerke/aos-photo-community"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: :sonoma

  app "AOS Photo.app"

  # Keep libraries, receipts and user settings in Application Support.
  zap trash: [
    "~/Library/Caches/AOS Photo",
    "~/Library/Caches/app.aos.photo",
    "~/Library/HTTPStorages/app.aos.photo",
    "~/Library/Logs/AOS Photo",
    "~/Library/Preferences/app.aos.photo.plist",
    "~/Library/Saved Application State/app.aos.photo.savedState",
    "~/Library/WebKit/app.aos.photo",
  ]

  caveats <<~EOS
    AOS Photo is Apple Silicon only and needs macOS 14 or newer.
    Open-source GitHub builds are ad-hoc signed unless the release was
    notarized. If macOS blocks the first launch, Control-click AOS Photo
    and choose Open.
  EOS
end
