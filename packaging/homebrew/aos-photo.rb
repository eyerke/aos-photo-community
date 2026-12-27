# Homebrew cask for Studio—Y Photo.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.4.1"
  sha256 "c697175c0a71894e2e5f0d086ece650407b9b57252d4e90689838e2273359515"

  url "https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/Studio-Y-Photo-macOS-#{arch}-notarized.dmg"
  name "Studio—Y Photo"
  desc "Local photo editor for culling, editing, and exporting shoots"
  homepage "https://studioy.co/photo"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: :sonoma

  app "Studio—Y Photo.app"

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
    Studio—Y Photo is Apple Silicon only and needs macOS 14 or newer.
    Quit AOS Photo before opening the new app. Both use the same library.
    Agency OS LLC signed this build. Apple notarized the app and disk image.
  EOS
end
