# Homebrew cask for Studio—Y Photo.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.5.5"
  sha256 "fe19d752ae19e90f996b4dfeb5f316cd000d9b9a41b44dc41e6993f49459523b"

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
