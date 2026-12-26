# Homebrew cask for AOS Photo.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.1.1"
  sha256 "7fd3766777db6fc6bf4186e92dd866b7c1f87bb120cdd1edc8775e204ec350bd"

  url "https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/AOS-Photo-macOS-#{arch}-notarized.dmg"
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
    Agency OS LLC signed this build. Apple notarized the app and disk image.
  EOS
end
