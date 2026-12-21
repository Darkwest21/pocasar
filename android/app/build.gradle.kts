plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
val vc = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
android {
    namespace = "cz.pocasar"
    compileSdk = 35
    defaultConfig {
        applicationId = "cz.darkwest.pocasar"
        minSdk = 26
        targetSdk = 35
        versionCode = vc
        versionName = "1.0.$vc"
    }
    signingConfigs {
        create("rel") {
            val ks = System.getenv("KEYSTORE_FILE") ?: error("Chybí KEYSTORE_FILE (podpisový klíč ze secrets)")
            storeFile = file(ks)
            storePassword = System.getenv("KEYSTORE_PASS")
            keyAlias = "pocasar"
            keyPassword = System.getenv("KEYSTORE_PASS")
        }
    }
    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("rel")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core:1.13.1")
    implementation("androidx.webkit:webkit:1.12.1")
}
